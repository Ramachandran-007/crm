# S03 Durable workflows: design

- **Status:** approved by the security reviewer (review §2), 2026-12-25. The owner accepted all eight points of §16 on 2026-12-26: D-53 to D-60 (`docs/decisions/S03-ratified.md`). Design only: no product code, no migration file.
- **Security review:** `docs/evidence/S03_SECURITY_REVIEW.md` §1: approved with the exact changes (a) to (i) of its §1.12. They are made here; §15.1 lists the four places where this text differs, and why. The reviewer accepted all four in §2. Test list: `docs/security/S03_SECURITY_TEST_LIST.md`.
- **Base:** `main` 219caca (S02 signed).
- **Sources:** blueprint line 1222 (S03 row), WF-02, WF-10, §8.1, §9.5, §9.6, §15.2, §17; adr-003, adr-004, adr-007, adr-008; `S02-ratified.md`; `S02_GATE.md` §7; `S02_COMMAND_CONTRACT.md`; `S02_DB_RELAY_DESIGN.md`; `STATE_MACHINES.md`. The roadmap files on `origin/claude/roadmap-s02-plus` were read as proposals only.
- **Marks:** **P** = seen in a probe with a throwaway prototype (§14). **R** = seen in the reviewer's probe (review §1). **U** = UNVERIFIED. No row is a product test yet.

**Exit line:** a synthetic goal runs through a durable workflow; workers are killed in the middle of an operation; no goal is lost and no effect is repeated.

## 1. The design in short

1. **PostgreSQL is the authority. Temporal only remembers what to do next.** If all Temporal data is lost, every workflow can be started again from PostgreSQL without repeating an effect (P, §14 J).
2. The relay makes **one kind of call** for every goal event: "start the goal's workflow if it does not exist, and tell it that the goal changed". Repeats and reordering are harmless.
3. A signal is **only a hint**. The workflow reads the goal again; it never believes the signal.
4. Every effect is one database transaction with a **stable operation key**. A repeated activity finds the key and changes nothing.
5. Every effect locks the goal row and checks its state first. So a pause that is committed stops the next effect even if its signal never arrives.
6. S03 writes two states by itself: `planning` and `failed`. It never writes `running` or `completed`.
7. A monitor outside the relay finds held events and goals without a workflow. It reads only fixed columns and can write nothing in the database.

```
API ──commit──> goals + domain_events + outbox_events
                                          │ relay process (relay role + app role)
                                          ▼
                       Temporal: start-if-missing + signal "goal_changed"
                          │                                  ▲
        workflow worker (no database string)                 │ start-if-missing only
                          │ activity tasks                   │
        activity worker (app role) ──tx──> PostgreSQL ──read─┴ monitor (monitor role, read only)
```

## 2. From event to workflow

### 2.1 Identity

| Item | Value |
|---|---|
| Workflow type | `GoalWorkflow` |
| Workflow ID | `goal/<tenant_id>/<goal_id>`, both lower-case UUIDs. One function builds it; one function parses it |
| Input | `GoalRef(tenant_id, goal_id)`, nothing else |
| Signal | `goal_changed(version)` |
| Task queue | `goal_control` |
| Start by the relay | signal-with-start, reuse policy `REJECT_DUPLICATE` |
| Start by the monitor | plain start without a signal, reuse policy `ALLOW_DUPLICATE_FAILED_ONLY` (§8). Every run begins with a read, so no signal is needed |
| Memo, search attributes | Never set by any start call (SR-120) |

### 2.2 The consumer `workflow_starter`

It **replaces** `delivery_probe`. The relay still accepts exactly one subscribed consumer, so the one receipt per event is also one receipt per consumer. The reviewer accepts this as the answer to SR-84 for S03 (review §1.1), with two conditions: `check_consumers` refuses a second consumer and refuses `delivery_probe` as the live one, and the predecessor rule names the retired consumer (§2.5). The stage that adds a second consumer must first build the per-consumer delivery rows of DB design §2.9 (S03-SEC-60).

A network call is not allowed inside a database transaction (blueprint §8.1, §9.6), so one delivery now has three parts:

| Part | What | Limit |
|---|---|---|
| A. Check | Transaction as the app role under the event's tenant: read the event, validate, the goal exists, the predecessor is delivered. If the inbox row exists already: done | 4 s |
| B. Tell Temporal | signal-with-start. "Already started" (the workflow has ended) is success | 4 s, **hard limit around the whole call** |
| C. Receipt | Transaction: insert the inbox row, `ON CONFLICT DO NOTHING` | 2 s |

Then the relay acknowledges as in S02. The sum is the present `dispatch_timeout` of 10 s, so lease, batch and the 1 hour limit stay as they are.

The hard limit is needed: with the SDK's own `rpc_timeout` of 4 s, calls to a stopped server took 6.0 s and 8.9 s, because it applies per retry (P). `asyncio.wait_for` ended the call after 4.0 s (P).

### 2.3 Crash and order table

| Case | Result |
|---|---|
| Relay dies after B, before C | Delivered again. B signals the same workflow again (P: same run ID four times). One workflow |
| Relay dies after C, before the acknowledgement | Delivered again; A finds the inbox row; acknowledged |
| An older event arrives after a newer one | Cannot happen through the relay (claim order, S02). If it does, the workflow reads the goal again and sees the newest state |
| The event arrives after the workflow has ended | "Already started" is success (P). If the goal is still open, the monitor repairs it (§8) |
| Temporal is down, slow, or refuses one workflow | §2.4 |
| The workflow's own events (`goal.planning_started`) come back as a signal | One extra read at most |

### 2.4 Errors of part B: an outage pauses the relay, a refusal delays one event (SR-116)

With the S02 rules, eight failed attempts take about two to four minutes, then the event is quarantined and nobody may release it (D-49). That would turn a short Temporal outage into lost goals. The opposite rule, "never count anything", is wrong too: a refusal that belongs to one workflow would stop delivery for every tenant. So part B sorts its errors by gRPC status:

| Error of part B | Meaning | The relay |
|---|---|---|
| Workflow already started | The workflow has ended | Success |
| UNAVAILABLE, DEADLINE_EXCEEDED, CANCELLED, RESOURCE_EXHAUSTED, a connection error, the hard limit of 4 s | **The workflow service is not available** | Gives this claim and the rest of the batch back without counting (`give_back`). Pauses 1, 2, 4 … 60 s before it claims again |
| Every other status (INVALID_ARGUMENT, FAILED_PRECONDITION, NOT_FOUND, PERMISSION_DENIED …), and any error raised before the call | **A refusal: a fault of this one workflow** | Counts the attempt, delays this event only, logs a fixed code, goes on with the batch. **Never quarantines** |

CANCELLED is in the first group because a frozen server gave exactly this status in our probe (`RPCError 1`, P).

A connection cut during the call reaches us as UNKNOWN with the text `transport error`, which the SDK writes itself (P, T5). Only this exact text puts UNKNOWN into the first group; every other UNKNOWN is a refusal, because a wrong refusal delays one event and a wrong outage would stop all tenants.

The pause also applies when the database is away. This closes **SR-103**. The API keeps accepting goals; events wait in PostgreSQL.

**Quarantine stays** for part A (event invalid, aggregate not found, predecessor missing) and for the S02 sweep, which stops an event whose delivery kills the relay again and again.

**Lost leases (review section 18).** A lost lease counts as an attempt, as a crash does. 8 stalls longer than the lease, each while one event is claimed, quarantine it for good. Accepted for local S03. Look again with SR-102 and SR-103 before the pilot profile, for example with a quarantine reason that tells lost leases apart from failures.

**Which S02 mechanism carries a refusal.** The columns `attempts`, `next_attempt_at` and `last_error_code` of `outbox_events`, with one new fixed statement in `queue.py`, beside `fail` and `give_back`:

```sql
UPDATE outbox_events
   SET claim_token = NULL, claimed_until = NULL, attempts = LEAST(attempts, 4),
       last_error_code = :code, next_attempt_at = now() + :wait
 WHERE id = :id AND claim_token = :token AND claimed_until > now() AND published_at IS NULL
```

| Question | Answer |
|---|---|
| Why `LEAST(attempts, 4)`? | The claim adds 1 to `attempts`, takes only events with fewer than `max_attempts` (8), and the sweep quarantines at 8. Plain `fail` would therefore end in quarantine. With the limit, a refused event goes 1, 2, 3, 4, 5, 5, 5 … and never reaches 8 by refusals: 20 refusals in a row, not quarantined (P) |
| Is the crash protection still there? | Yes. Four claims in a row that never end still lead to quarantine (P). The relay refuses to start with `max_attempts` below 8 |
| How long is the wait? | The S02 formula for attempts 1 to 3 (1, 2, 4 s), then always **300 s** |
| Does 0003 allow it as it is? | **Yes: no constraint, policy or grant changes.** The relay role has UPDATE on all columns named above. All constraints hold. The statement ran as the relay role (P) |
| Why not a wait of up to 1 hour, as in the review? | The policy `outbox_events_relay_bounded_wait` (SR-85) allows at most 300 s: 3600 s gave 42501 (P). Longer waits would need a wider policy in 0004. One refused call per event in 5 minutes takes 2 to 4 ms (P), so there is no reason to widen it |
| Does it slow other events? | No. Refused events are retries, and retries are claimed one at a time, in turn with batches of first attempts (S02) |
| Who notices? | `held_events.sql` looks at the age of the event, not at `attempts`. So after 1 hour the monitor reports `waiting_too_long`. The relay's log has the reason at the first refusal |
| Later events of the same goal | They wait behind the refused one (claim order). The goal itself is not affected: a pause or cancel is already committed in PostgreSQL, and every effect checks it |

**When the signal limit is reached.** Temporal accepts 10 000 signals per run, then refuses with INVALID_ARGUMENT (R, P).

1. **With a running worker** the limit is not reached in normal use: the workflow asks after each read whether the SDK suggests to continue as new, and then starts a new run with an empty history.
2. **Without a worker** signals pile up, because only a worker can continue as new. The run stays open. From signal 10 001 on, the relay gets refusals for this goal only; another goal was still accepted in the same moment (P).
3. **When a worker is back,** the workflow reads the goal once. Many signals mean one read, because they only set `dirty`. It then continues as new: 1.4 s after the worker started, a new run with a history of 3 events was open (P).
4. The next try of the refused event, at most 300 s later, is accepted (P: the same call succeeded), and the later events follow. Nothing is lost by the refusal, because the workflow has already read the newest state.
5. If Temporal ends a run because its history is too long, the last state is not "completed", and the monitor starts it again (**U**).

### 2.5 Change of consumer: a trap found by a probe

The dispatcher requires that the *same* consumer has processed the previous event. For a goal created under S02 and paused under S03 this gave `Rejected predecessor_missing` (P), so the event would be quarantined for good. **Rule (SR-121):** the predecessor check accepts an inbox row of the live consumer or of a retired consumer (`delivery_probe`), from a fixed list. The existing statement stays, with `i.consumer = ANY(:accepted)`. It needs no new right and does not depend on outbox rows. Receipts of `delivery_probe` stay as they are, and none is invented.

Goals whose events were all delivered in S02 have no workflow. The monitor starts one for each (§8). No backfill script is needed.

## 3. The workflow

Deterministic code only: no database, network, clock, random number or file access. The SDK sandbox stays on; it refused `datetime.now()` in a probe (P).

```
loop:
  dirty = false
  g = read_goal()
  goal not found, terminal status, or not_this_goal -> end
  tenant not active                          -> wait, with the 1 hour timer only
  deadline passed                            -> fail_goal(g.row_version); loop
  paused                                     -> wait
  accepted                                   -> start_planning(g.row_version); loop
  planning                                   -> synthetic_step(1), (2), (3), those not done yet
                                                an answer other than applied/repeated -> loop
  if the SDK suggests it: continue as new with the same input
  wait until dirty, or 1 hour, or the deadline + 1 s; whichever is first
  if the last read was less than 1 s ago: wait for the rest of that second
```

- **`goal_changed(version)`** sets `dirty`. It does not store the number: a forged signal with a huge version would otherwise keep the loop spinning. `dirty` is cleared *before* the read, so a signal that arrives during the read causes one more read.
- **Every run starts with a read.** A signal received by an earlier run of a continue-as-new chain is not handed to the next run (P: "run 3 saw no signal"). It does not matter, because the next run reads.
- **Every hour** the workflow reads the goal anyway. This covers a lost signal and a tenant that is active again. A signal cannot be expected for the second case, because a tenant change writes no goal event.
- **No fast loop.** For a suspended tenant a deadline that has passed is not a timer, because it would fire again at once. Two reads are at least 1 s apart, so a flood of signals gives at most one read per second. A test counts the reads (S03-SEC-22).
- **Continue as new** keeps the history short for goals of up to 366 days. The ID stays taken (P).
- **Query `state`** returns status, last seen version, finished steps and `parked`. It changes nothing. There is one signal, one query and no update handler. Tests and operators use the query. The API does not: it reads PostgreSQL. A query without a worker fails after its timeout (P: 3.0 s), so nothing may depend on it.
- **The workflow never fails because of technical trouble.** It catches every activity error (§6), with one exception: a cancel request from outside is not caught. The run then ends as cancelled, and the monitor starts it again (P, S03-SEC-28).

## 4. Activities and operation keys

### 4.1 The four activities

| Activity | Transaction | Writes |
|---|---|---|
| `read_goal` | Read only | Nothing |
| `start_planning(row_version)` | One | `accepted → planning`, event `goal.planning_started`, operation row |
| `synthetic_step(n)`, n = 1, 2, 3 | One | Operation row with a digest of goal ID and n. No goal change, no event |
| `fail_goal(row_version)` | One | `→ failed`, event `goal.failed`, operation row |

There is no model, no paid call, no outbound call and no generated SQL. All statements are fixed text with bound parameters.

Every answer is `Snapshot(outcome, status, row_version, seconds_left)`, with `outcome` one of `read`, `applied`, `repeated`, `stale`, `tenant_not_active`, `goal_not_found`.

### 4.2 The transaction of an effect

1. Check that the activity's own workflow ID equals `goal/<tenant>/<goal>` of its input. If not: `not_this_goal`, never retried.
2. `tenant_transaction` as `revenueos_app`, `transaction_timeout` 5 s.
3. Read goal and tenant status with `FOR UPDATE OF` the goal row. No row: `goal_not_found`.
4. Insert the operation row, `ON CONFLICT DO NOTHING`. No new row: return `repeated` with the present state, change nothing.
5. Check: tenant `active`; status allowed; `row_version` as expected (transitions only); for `fail_goal` also `deadline <= now()` in the database. If a check fails: **roll back** and return `stale` or `tenant_not_active`, so that a refused operation leaves no key behind.
6. Transition: the conditional UPDATE of the API (status **and** `row_version`), then the event in ledger and outbox. Zero rows: roll back, `stale`. Never a retry loop.
7. Commit.

**Lock order gives a clear answer to "pause during a step".** A pause waits for the step's transaction and commits after it; the next step sees `paused` and does nothing (P, both halves).

### 4.3 Operation key

Table `goal_operations`, primary key `(tenant_id, goal_id, operation_key)`:

| Operation | Key |
|---|---|
| Start planning | `planning:<row_version before>` |
| Synthetic step | `step:<n>` |
| Fail | `failed:<row_version before>` |

The key never contains the attempt number, run ID or activity ID. The roadmap proposed workflow ID and activity ID. That is not enough here: after a restart from PostgreSQL the new run can number its activities differently.

This key is internal. The operation key for external effects (adr-008 §10) comes with S07 and is not decided here.

### 4.4 Role

The activities use the existing `revenueos_app` role and string (default OD-1, as D-26 did for the dispatcher). It already has every right they need, except on the new table. A role of its own for the worker is due with SR-83, before the first non-local deployment.

**One writer of goal state.** The conditional UPDATE and `write_event` move from `apps/api/store.py` to one module in `packages/persistence`, used by the API and by the activities. A CI check allows `UPDATE goals`, `INSERT INTO domain_events` and `INSERT INTO outbox_events` in that module only (tests, seed and migrations excepted). The activities may call only this module and the fixed insert of the operation row.

**The input of an activity is not trusted.** Temporal has no login, so tenant and goal come from whoever started the workflow. Step 1 is a sanity check, not an authorization. The authority is step 5: an activity can only do what the real workflow would do in that state.

**Event fields of a system transition:** `actor_type = system`, `actor_id = goal-workflow`, database time, `causation_id` = the goal event with the version the decision was based on, `correlation_id` copied from it. `trace_id` is empty, because no request caused the event; `correlation_id` and `causation_id` keep the audit chain (review section 20).

**Audit.** `audit_log` records commands of people and agents. A system transition is recorded by its permanent ledger event with a system actor; it gets no audit row (default OD-4).

## 5. States in S03

| Transition | Who | S03 |
|---|---|---|
| `accepted → planning` | Workflow | **New** |
| `accepted`, `planning`, `paused` → `failed` | Workflow, reason `deadline_passed` only | **New** (D-56) |
| → `paused`, → `cancelled` | A person, through the API | As in S02 |
| `paused → planning` | A person, through the API | **Works now for real goals.** Replaces the limit of D-45 |
| `paused → accepted` | A person, through the API | **New** (D-55): only for a goal that was paused in `accepted`. Who may resume does not change (D-35). A goal paused in `awaiting_approval` is still refused (D-28) |
| → `running` | – | Not written: it needs an accepted plan (S04) |
| → `completed` | – | **Not written.** There is no real work yet, so there is no success to prove (D-57) |
| → `blocked`, `paused_budget`, `awaiting_approval` | – | Not written (S04, S07) |

After its three synthetic steps a goal stays in `planning` with an open workflow, until it is cancelled or its deadline passes. Every state S03 can produce has a way out and a time limit.

**Contract 0.5.0** (MINOR): events `goal.planning_started` (`accepted → planning`, reason `workflow_started`) and `goal.failed` (reason `deadline_passed`). `GOAL_TRANSITIONS` gets one entry, `paused → accepted` (D-55); `goal.resumed` may then name `accepted` as its new status. Readers are deployed before writers: relay and API first, then the workers.

### 5.1 Pause, resume, cancel against a running workflow

The API transaction of S02 does not change and never calls Temporal.

| Case | Result |
|---|---|
| Signal arrives | The workflow reads and waits, goes on, or ends |
| Signal late or lost | No effect starts after the commit of a pause or cancel, because each effect checks the row (P: goal `paused`, one step, no second one). A lost resume or cancel is found at the hourly read |
| Pause while a step runs | The step commits first, or it finds `paused`. Never both |
| Cancel while a step runs | The same. The workflow then ends with `cancelled` (P) |
| Pause before the workflow has started | The workflow starts, reads `paused` and waits |
| Resume | `planning` again; only the missing steps run (P) |

No activity is cancelled from outside in S03: each lasts at most seconds, and none has an external effect. Finding and showing external operations in flight (WF-10) comes with S07.

## 6. Deadline, timeouts and retries

**Deadline.** The workflow sleeps until about the deadline. The decision is made by `fail_goal` in the database, on database time. If the timer fires early, the activity answers `stale`. A goal whose deadline has already passed when S03 starts becomes `failed` in its first run.

**Only the deadline writes `failed`.** Technical trouble never does.

| Item | Value (proposal, unmeasured) | Rule |
|---|---|---|
| Transaction limit in an activity | 5 s | Shorter than the next line, so a timed-out attempt has ended in the database before the next one starts |
| Start-to-close | 10 s | Every activity has one |
| Retry | 1 s, factor 2, at most 60 s, at most 10 attempts | Never unlimited |
| After 10 attempts | The workflow is `parked`: sleep 5 min, then start again with a read | The goal stays open; the monitor reports it (§8) |
| Workflow execution or run timeout | None | It would end a workflow behind the database's back |
| Heartbeat | None in S03 | No activity is longer than 10 s. Required from S04 for longer ones |

| Never retried | Why |
|---|---|
| `not_this_goal`, invalid input | Trying again cannot help |
| `goal_not_found`, `stale`, `tenant_not_active` | They are answers, not errors |
| An activity of an unknown error type | It **is** retried, within the limit: every effect is protected by its key |

**Error texts must not reach the history.** Without a filter, a database error put its SQL parameters into the history (P: the marker text appeared three times). An interceptor on the activity worker replaces every error by a fixed code and the type name, raised `from None`, because the failure in the history contains the whole chain of causes with their texts (SR-120); then the marker appeared zero times (P). File names of our code stay visible in the stack trace. The SDK also writes to its own log; its native logger is switched off, and its Python logger goes through the allow-listed JSON logger.

## 7. Suspended tenants, cursor, readiness

| Point | S03 | Decided by |
|---|---|---|
| Tenant suspension during an effect (SR-122) | The tenant status is read without a lock: a suspension that commits while an effect's transaction runs can be followed by that one effect. A lock would need an UPDATE right on `tenants`, which the app role must not get | Residual, accepted for S03 (reviewer) |
| Suspended tenant (D-50) | Its events are still delivered, so that nothing is held or quarantined. But its workflow **does nothing**: no transition, no step, no `failed`. It goes on within one hour after the tenant is active again. An overdue goal then becomes `failed` | D-54 |
| Event cursor (D-31) | No separate counter. The versions of a goal's events are 1, 2, 3 … without gaps, and synthetic steps write no event, so the goal version *is* the counter. The cursor stays an opaque string, so this can change later | D-60 |
| Readiness (Q-172) | `GET /health/ready` also answers 503 if `alembic_version` is not in the list of revisions the code supports (`0004` in S03). Grants are checked at process start, not here. Temporal is **not** part of it: the API accepts goals without Temporal | Default OD-6 |
| Quarantine release (D-49) | Still nobody. §2.4 removes the case that would have needed it | D-59 |

## 8. Monitor and reconciliation

`revenueos-monitor`: its own process, with a loop of 60 s or `--once`. It holds the monitor string and a Temporal client. It never holds the relay or app string. This answers **SR-85 item 2**.

**Role `revenueos_monitor`:** LOGIN, no other attribute, connection limit 2, member of no role, no role a member of it. The migration and the operator step both check this (SR-109 to SR-113, SR-123). `default_transaction_read_only = on` is a convenience; the boundary is the missing write grants. SELECT on columns only:

| Table | Columns |
|---|---|
| `outbox_events` | `id`, `tenant_id`, `aggregate_id`, `occurred_at`, `published_at`, `delivered_by`, `quarantined_at` |
| `consumer_inbox` | `tenant_id`, `consumer`, `event_id` |
| `goals` | `id`, `tenant_id`, `status`, `deadline`, `created_at`, `status_entered_at` |
| `tenants` | `id`, `status` |

It needs one SELECT policy per table that shows all tenants, `TO revenueos_monitor` only. This is a new exception to tenant isolation, for IDs, states and times only. A probe with a similar role saw rows of both tenants, but was refused `original_intent`, `payload`, `audit_log` and every UPDATE (P).

| Finding | Condition | Action |
|---|---|---|
| `quarantined`, `waiting_too_long`, `published_without_inbox_row` | The existing query file `held_events.sql`, limit 1 hour | Alert |
| `missing_workflow` | Goal not terminal, no event waiting or quarantined, older than 5 min, no open workflow | **Start it** (§2.1) and report |
| `workflow_closed_early` | The same, but the last run ended as completed | Alert only: this is a bug |
| `orphan_workflow` | Open workflow, goal absent or terminal for more than 2 h | Alert only |
| `unknown_workflow` | ID is not a goal ID | Alert only |
| `foreign_workflow` | Open workflow with a goal ID whose type is not `GoalWorkflow` or whose task queue is not `goal_control` (SR-117) | Alert only |
| `workflow_task_failing` | Open workflow of an open goal; its current workflow task is at attempt 3 or more (SR-129) | Alert only |
| `workflow_not_running` | The same, but no worker has taken the task for more than 5 min (SR-129) | Alert only |
| `deadline_overdue` | Active tenant, goal not terminal, deadline more than 15 min ago | Alert |
| `accepted_too_long` | Active tenant, more than 1 h in `accepted` | Alert |

- An alert is one JSON line with level ERROR, IDs and a fixed name. `--once` ends with 0 (no finding), 4 (findings), 1 (could not check). A refusal to start is 3, as in every process. "Could not check" is never reported as clean.
- The list of open workflows from Temporal can be late. Before it acts, the monitor asks for that one workflow directly.
- A goal with a quarantined event is **not** started: the monitor must not walk around the quarantine.
- It makes only list, describe and start calls. It never signals, cancels, resets or terminates a workflow, and it never writes to the database.
- **`foreign_workflow`: what the operator does.** The goal stands still: the relay's call succeeds, but no code of ours runs, and Temporal allows only one open workflow per ID. In a local setup it means that another program on this computer used the ID.
  1. Look at type, queue and start time: `temporal workflow describe -w <ID>`. Only `temporal workflow show -w <ID> --detailed` shows the identity of the program that started it (P, T10).
  2. Find out which program started it, and stop that program. Otherwise it comes back.
  3. End it: `temporal workflow terminate -w <ID> --reason foreign_workflow`.
  4. Run the monitor with `--once`. A terminated workflow does not block the ID, so the monitor starts the real one, which reads the goal from PostgreSQL. This first run reports `missing_workflow` with `started` and exits 4. Run it again: exit 0 (P, T10).

  The steps go into the runbook (T10). If the foreign workflow ended as *completed*, the ID is blocked (P) until the server forgets it (24 hours), and the finding is `workflow_closed_early`.
- A Temporal with login (OPEN-04) must limit the monitor to starting `GoalWorkflow` on `goal_control` (S03-SEC-62).
- Starting is safe even if the monitor is wrong or taken over: the workflow reads the goal under its tenant, and the keys block repeats (P, §14 G and J).

**Residual:** nobody watches the monitor. A dead monitor is silent. Local S03 accepts this; an external heartbeat is due with S10.

## 9. Temporal: data, limits, access

**What may be in the history:** tenant ID, goal ID, event version, status, row version, seconds left, step number, fixed codes, process names. The probe history of 30 events held exactly these; the goal's text was not in it (P).

**Never:** `original_intent`, `goal_spec`, names, principal IDs, reasons typed by people, amounts, error texts, connection strings, tokens. A test decodes every payload of every recorded history and compares its field names with a fixed list. It also checks failure causes, identities, and that memo and search attributes are empty.

| Limit | Value |
|---|---|
| Our payloads | At most 1 KB each, checked by the test. All fields are bounded |
| Temporal's own limits, seen | 300 000 bytes accepted; 3 000 000 bytes refused ("Blob data size exceeds limit", `PayloadsTooLarge`) (P) |

**Processes:**

| Process | Relay string | App string | Monitor string | Temporal |
|---|---|---|---|---|
| API | – | yes | – | – |
| `revenueos-relay` | yes | yes (SR-83) | – | start and signal |
| `revenueos-workflow-worker` | – | – | – | polls workflows |
| `revenueos-activity-worker` | – | yes | – | polls activities |
| `revenueos-monitor` | – | – | yes | list, describe, start |

Each process refuses to start if it holds a string that is not in its row (`check_environment` exists). Two worker processes on one queue are enough: a worker polls only for the kind of task it has registered. The other queues of adr-003 come with the stages that need them (default OD-2).

**Access.** The local dev server has no login. Any local process can start, signal or end workflows. So nothing in Temporal carries authority:

| Attack | Result |
|---|---|
| Forged signal | One extra read |
| Workflow of another type or queue under a real goal's ID | The relay's call is accepted (R) and the goal stands still. Finding `foreign_workflow` (§8) |
| Signal flood up to the limit of a run | Only this goal's events are delayed (§2.4) |
| Cancel request from outside | The run ends as cancelled; the monitor starts it again |
| Workflow reset | The activities run again and meet their keys |
| Reading histories, lists and queries | Any local process sees tenant IDs, goal IDs and states of all tenants: the same as the monitor, no content |
| Flood of forged workflows | Load only, no wrong effect. The activity worker runs at most 5 activities at once on a pool of 5 connections. Accepted for local |
| Web page that reads the UI port (DNS rebinding) | The UI answers for any `Host` header (R), so its port is not published by default (SR-118) |
| Workflow under another ID for a real goal | Every activity refuses; goal untouched (P). The workflow ends; the monitor reports an ID that is not a goal ID |
| Tenant A's goal under tenant B's ID | `goal_not_found` (P) |
| Workflow terminated | The monitor starts it again; no effect is repeated (P) |
| `GoalWorkflow` started under a real goal's ID with an input that cannot be decoded (SR-130) | The run stays open and the goal stands still. No activity runs, PostgreSQL is untouched. Finding `workflow_task_failing` (§8) |

**Outside inputs to a goal's workflow (review section 20):** signals, queries, updates, floods, reset, cancel and terminate leave no goal workflow stuck. Only a start input that cannot be decoded does, and `workflow_task_failing` reports it (SR-130).

**UI port (SR-118).** The UI port is not published by default; a separate profile publishes it for a person who asks. In the compose file: the service of the profile `workflow` runs with `--headless` and publishes only the gRPC port on 127.0.0.1. A second service, profile `workflow-ui`, has the same image, volume and gRPC port, runs with the UI and publishes container port 8233 (host port 58233) on 127.0.0.1. `docker compose config` on a scratch copy showed the UI port only for `workflow-ui` (P). The two services must not run together. They use the same host port, so the second one fails to start: `port is already allocated` (seen by T7b with the real compose file, 2026-12-26).

All S03 processes refuse a Temporal address that is not loopback, and every profile except `local` and `test`. A server with login, TLS and its own namespace is part of OPEN-04 (S10).

**Identity (SR-119).** Every client and worker sets `identity` to `revenueos-<process>`, for example `revenueos-activity-worker`. The default `pid@hostname` (R) is never used: it would write the name of the recording computer into history files in a public repository. The history-file check refuses every other identity.

The dev server keeps closed workflows for 24 hours (P: `WorkflowExecutionRetentionTtl 24h0m0s`). After that an old event could start a finished goal's workflow again. It would read a terminal state and end (**U**, reasoned).

## 10. Workflow versions and replay

1. **History files.** `packages/orchestrator/tests/histories/<contract version>/<case>.json`, recorded from real synthetic runs by a script: normal run, pause and resume, cancel, deadline, retry, parked, continue as new. Files are only added. A CI check refuses a change, a removal, and any identity that is not on the fixed list.
2. **Replay test (W7).** Every file is replayed against the present code on every change. It needs no server. An incompatible change failed with `NondeterminismError`, and the same change behind `workflow.patched` passed (P).
3. **Rule.** A change to the order or kind of workflow commands goes behind `workflow.patched("<name>")`. In S03 no patch branch and no history file is ever removed (OD-12): every file must replay, and without the old branch the files from before the patch would not.
4. **Not used:** Temporal's worker deployment versions. They would need old workers to stay alive for up to a year. Look at this again in S10.
5. **If a bad version is deployed anyway:** the workflow stays open and stops, it does not fail (P: status `RUNNING`). With corrected code it went on to its end (P).

**Rollback:**

| What | How |
|---|---|
| Worker code | Go forward with corrected code. Going back is not safe by itself: old code on a history with a patch gave `NondeterminismError` (P). **Last resort:** deploy the old code, terminate the open workflows, let the monitor start them again from PostgreSQL |
| Relay | **Never run the S02 relay after 0004.** It does not know the new events and would quarantine them for good. It cannot start by accident: with one new app grant it stopped with exit 3, `role differs from the catalog` (P) |
| Everything | Stop relay and workers. Goals and events wait in PostgreSQL. The API goes on |
| Migration 0004 | Downgrade is refused if `goal_operations` has rows or a new event type is in the ledger. Before that it is clean |

## 11. Migration 0004 in outline, and operator steps

1. Precondition: role `revenueos_monitor` exists with the attributes of §8, is a member of no role and has no members. Otherwise the migration fails and the database stays at 0003.
2. Table `goal_operations`: `tenant_id`, `goal_id`, `operation_key` (CHECK `^(planning:[1-9][0-9]{0,8}|step:[1-3]|failed:[1-9][0-9]{0,8})$`), `result_digest` (NULL or 64 hex digits), `created_at` (database time). Primary key §4.3. Foreign key `(tenant_id, goal_id)` to `goals`. Row security enabled and forced, standard tenant policy.
3. **First revoke, then grant.** The owner's default privileges give the app role INSERT, SELECT **and UPDATE** on a new table (P). The app role keeps SELECT and INSERT only.
4. The column grants and SELECT policies of the monitor role (§8), and one restrictive policy per table that limits it to SELECT.
5. No change to `goals`, `domain_events`, `outbox_events`, `consumer_inbox` or `audit_log` columns. Migrations 0001 to 0003 are not touched.
6. `role_catalog.py` and `check_migrations.py` get the new entries.

**Operator steps (local), one command each:**

| Step | Command |
|---|---|
| 0 | The owner adds `REVENUEOS_MONITOR_PASSWORD` to their own `infra/local/.env` |
| 1 | `infra/local/s03-operator.sh before-migration` creates the monitor role, or refuses if it exists with anything else than §8 says |
| 2 | `make migrate` |
| 3 | `infra/local/s03-operator.sh after-migration` checks the catalog |
| 4 | `make up` with the `workflow` profile |
| 5 | `make worker` starts relay, both workers and monitor |

## 12. Tests

### 12.1 Kill tests

Real processes, real PostgreSQL and a real Temporal dev server, each test session with its own containers, ports and volume. The SDK's time-skipping test server is not reachable here. Kills are SIGKILL at a fixed point, in profile `test` only (D-12). **"Seen"** = the prototype passed.

| ID | Exact point of the kill | Check that proves it | | S03-SEC |
|---|---|---|---|---|
| W1 | Activity worker: before the transaction, and before COMMIT. For `start_planning`, a step and `fail_goal` | One operation row per key, one event, attempt 2 in the history | Seen (first two) | 09, 53 |
| W2 | Workflow worker, while the steps run | After the restart the finished steps are not run again: attempt 1 each | Seen | 54, 53 |
| W3 | Activity worker: after COMMIT, before the answer. The same three | As W1; the second attempt answers `repeated` | Seen (first two) | 09, 53 |
| W4 | Temporal server killed, then started with its volume | Same run ID, goal goes on | Seen | 53 |
| W4b | Temporal server **and its volume** removed | The monitor starts the workflow; no step or event is repeated | Seen (the call was made by hand) | 40, 53 |
| W5 | Relay: after the Temporal call, before the receipt; and after the receipt, before the acknowledgement | One workflow run, one inbox row, event published | U (repeated calls: seen) | 35, 53 |
| W6 | No kill: pause and cancel committed while a step runs, with the signal suppressed | No operation row with a time after the commit of the command | Seen (pause) | 13, 26 |
| W7 | Replay of all history files | §10 | Seen | 24 |
| W8 | After W1 to W6 with 50 goals in 3 tenants: monitor `--once` | Exit 0: every open goal has one open workflow, every open workflow has an open goal; `row_version` = highest event version | U | 37, 53 |
| W9 | Temporal frozen or stopped for longer than 8 attempts would last | No event quarantined, attempts unchanged, all delivered afterwards | U | 32, 53 |
| W10 | PostgreSQL stopped while a step runs, for longer than 10 attempts | Goal not `failed`; workflow parked; goes on afterwards | U | 25 |
| W11 | All processes at once, five times at random points | As W8 | U | 53 |
| W12 | Monitor, between describe and start | The next round starts one workflow | U | 40 |

"No lost goal" = W4, W4b, W8, W9, W11. "Repeated effects blocked" = W1, W3, W4b, W5.

### 12.2 Negative cases

| ID | Do | Expect | | S03-SEC |
|---|---|---|---|---|
| N3-01 | Activity with tenant B and tenant A's goal | `goal_not_found`, nothing written | P | 11 |
| N3-02 | Workflow under a wrong ID for a real goal | `not_this_goal`, not retried, goal unchanged | P | 12, 44 |
| N3-03 | `start_planning` or `fail_goal` with an old `row_version` | `stale`, no operation row, no event | U | 10, 16 |
| N3-04 | `synthetic_step` on a goal that is `accepted`, `paused`, `cancelled` or `failed` | `stale`, no row | P for `paused` | 15 |
| N3-05 | Any effect for a suspended tenant | Nothing written | P for `start_planning` | 10, 14 |
| N3-06 | `fail_goal` before the deadline | `stale` | U | 10, 17 |
| N3-07 | `fail_goal` on `cancelled` | `stale`; the goal stays `cancelled` | U | 10, 17 |
| N3-08 | Signal with version 2147483647, zero, a text | At most one extra read; the workflow goes on | U | 22 |
| N3-09 | 1000 signals to one workflow | No lost state; at most one read per second | U | 23 |
| N3-10 | An activity raises an error with a marker text in its SQL parameters | Marker not in history and not in any log | P for the history | 47 |
| N3-11 | Scan of all histories and all Temporal payloads of a full test run | Only the allowed field names | U | 47 |
| N3-12 | App role: UPDATE, DELETE on `goal_operations`; insert for another tenant | 42501 | U | 02 |
| N3-13 | Monitor role: every other column, table and every write | 42501 | P for a sample | 05, 06 |
| N3-14 | Workflow worker started with any database string; activity worker with the relay string; monitor with the app string | Refuses to start; no value shown | U | 08, 46 |
| N3-15 | Any S03 process with a Temporal address that is not loopback, or an unknown profile | Refuses to start | U | 45 |
| N3-16 | Relay with two consumers, or with `delivery_probe` | Refuses to start | U | 30 |
| N3-17 | S02 goal (receipt from `delivery_probe`), then pause in S03 | Delivered, not quarantined | U (the fault is P) | 31 |
| N3-18 | S02 relay against 0004 | Refuses to start | P with a similar table | 38 |
| N3-19 | Quarantined event: does the monitor start a workflow? | No; only an alert | U | 36 |
| N3-20 | Workflow code that imports SQLAlchemy, the persistence package or a network client | CI import check fails | U | 21 |
| N3-21 | A history file changed or removed | CI fails | U | 24 |
| N3-22 | Any path to `running`, `completed`, `blocked`, `awaiting_approval` or `paused_budget` in S03 code | None: a test compares all written states with §5 | U | 18 |
| N3-23 | Resume of a goal paused in `accepted`; resume of a goal paused in `awaiting_approval` | D-55: the first goes to `accepted`; that state is read from the database, never from the request. The second is refused (D-28) | U | 18 |
| N3-24 | One run at its signal limit without a worker, then events of another tenant | Those are delivered; the refused event is counted and not quarantined; after a worker start it is delivered within 300 s | P in parts | 23 |
| N3-25 | Each gRPC status in turn, CANCELLED included; an error before the call; a hang | As the table of §2.4 | U | 33 |
| N3-26 | 20 refusals of one event; then four claims that never end | Not quarantined; then quarantined by the sweep | P | 23, 33 |
| N3-27 | A workflow of another type, and one on another queue, under a real goal's ID | `foreign_workflow`; no start, no terminate. After the operator's steps of §8: the real workflow runs | P for the steps; the finding U | 41 |
| N3-28 | Reset, cancel request and terminate from outside | No repeated effect; cancelled and terminated ones are started again | P for cancel and terminate | 27, 28 |
| N3-29 | A client or worker without a fixed identity; a history file with a host name | CI fails | U | 48 |
| N3-30 | Compose configuration of the default and the `workflow` profile | The UI port is not published | P on a scratch copy | 50 |
| N3-31 | Any start call with a memo or a search attribute; an update handler | Test fails | U | 29, 47 |
| N3-32 | Monitor role with an attribute, a membership or a member | Migration and operator step refuse | U | 04 |

The column S03-SEC names the rows of `docs/security/S03_SECURITY_TEST_LIST.md` that decide the gate (D-41). Rows without a W or N3 case here: 01, 03, 07 (catalog, start and end of 0004, other roles unchanged), 19, 20 (one writer, event fields), 34 (no network call inside a transaction), 39, 42, 43 (monitor findings and calls), 49, 51, 52 (logs, egress, dependencies), 55 to 57 (CI). An implementer's own test is no evidence for a row.

**Test-only timers** (profile `test`): the hourly read, the parking time, the wait of 300 s and the monitor's limits. Every process refuses these settings in any other profile.

## 13. Work packages

One owner per file. **Order:** T0 and T7a first (T7a is small: versions, lock file, empty package). Then T1, T2 and T3 at the same time. Then T4, T5 and T6 at the same time. T8 and T9 write their tests against the text of §2 to §9 and may start with T4. The owner's answers to the other points do not block T1 to T3, except point 3 (one more transition in T1, added later if the answer is yes). The migration file of T2 waits for owner point 1 (D-27); the rest of T2 does not.

| ID | Content | Owns | Needs |
|---|---|---|---|
| T0 | Owner rulings as dated sections; question IDs; ADR additions (adr-003: ID, queues, versions; adr-004: new consumer; the PostgreSQL-only alternative and the agents plugin, both not used); SR-108, SR-114 | `docs/decisions`, `docs/architecture/ADR_QUESTIONS.md`, `docs/architecture/adr-*`, `docs/process` | – |
| T7a | Skeleton: version 0.5.0 and its pins, `temporalio==1.38.0`, empty `packages/orchestrator`, command names | All `pyproject.toml`, `uv.lock` | – |
| T1 | Contract 0.5.0: two events, event page entries, golden files, workflow and activity types, ID functions, consumer names | `packages/contracts`, `docs/contracts`, `tests/contract` | T7a |
| T2 | Migration 0004, role catalog, operator script, monitor password | `packages/persistence` except `goal_writes.py`; `infra/local/s03-operator.sh`, `s02-operator.sh`, `.env.example`, `run-with-env.sh`, `rotate*`; `tests/ci/check_migrations.py` | Owner point 1 |
| T3 | Shared writer of goal state and events; API uses it; readiness | `packages/persistence/…/goal_writes.py` and its own test file; `apps/api` | T7a |
| T4 | Workflow, activities, error interceptor, history files, replay test | `packages/orchestrator` | T1, T2, T3 |
| T5 | `workflow_starter`, three-part delivery, sorting of errors, refusal statement, pause, predecessor rule | `apps/workers`: `dispatcher.py`, `consumer.py`, `relay.py`, `queue.py`, and the shared files below | T1, T2 |
| T6 | Worker processes and monitor | `apps/workers`: `workflow_worker.py`, `activity_worker.py`, `monitor.py`, `temporal_client.py` (address check, fixed identity, native logger off), and their own test files | T1, T2 |
| T7b | CI and local stack: **compose file with the UI profile (SR-118)**, Make targets, checks for imports, history files, one writer and egress | `infra/local/docker-compose.yml`, `docker-compose.gate.yml`, `Makefile`, `.github`, `tests/ci/check_*.py` except `check_migrations.py`, `check_gate_report.py`, `check_frozen_records.py` and `check_question_ids.py` | T7a |
| T8 | Kill tests W1 to W12 (QA, not an implementer) | `tests/failure_injection`, with its Temporal helper | T4, T5, T6 |
| T9 | Security tests and CI rows (QA); `EXPIRES_AT_STAGE` and the floors, if owner point 6 is yes | `tests/security`, `tests/fixtures`, `tests/ci/test_*.py`, `tests/revenueos_gate.py`, `tests/gate_exclusions.toml`, `tests/ci/check_gate_report.py`, `tests/ci/check_frozen_records.py`, `tests/ci/check_question_ids.py`; the pinned counts change only after the security reviewer has approved the S03 run | T1 to T7 |
| T10 | Runbooks `WORKFLOW_VERSIONING.md` and monitor findings (`foreign_workflow`), `infra/local/README.md`, demo | `docs/runbooks`, demo script | T4 to T6 |
| – | Reviews, re-issue of DEPENDS rows, mutations (security reviewer) | `docs/security`, `docs/evidence/S03_SECURITY_REVIEW.md` | each package |

If a present test compares the contract version with the golden files, it is red between T7a and T1. Then T7a leaves the version at 0.4.0, and T1 changes version and pins in one commit of its own, agreed with T7a.

**Files that two packages need.** The owner makes the change; the other package only uses it.

| File | Owner | Also needed by | How it is settled |
|---|---|---|---|
| Every `pyproject.toml`, `uv.lock` | T7a | T1 (version), T4 (package), T6 (commands) | T7a sets all of them at once. Nobody else edits them |
| `packages/contracts/…/columns.py` | T1 | T5, T6 | T1 adds `WORKFLOW_STARTER_CONSUMER` and `RETIRED_CONSUMERS`; `DELIVERY_PROBE_CONSUMER` stays |
| `packages/persistence/…/__init__.py` | T2 | T3 | T3 does not touch it. Users import `revenueos_persistence.goal_writes` |
| `packages/persistence/…/role_catalog.py`, `roles.py` | T2 | T5, T6 | T2 adds `MONITOR_ROLE` and the new grants |
| `packages/persistence/…/held_events.py`, `held_events.sql` | T2 | T6 | Not changed; T6 only reads |
| `packages/persistence/tests/test_unit.py`, `test_schema_contract.py`, `conftest.py` | T2 | T1 (new values), T3 | T3 uses a new file `test_goal_writes_db.py` |
| Supported revisions for readiness | T3 | T2 | T3 writes the text `0004` in `apps/api`; T2 names the revision `0004`. No import |
| `apps/api/…/store.py`, `errors.py`, `profile_safety.py`, `config.py` | T3 | T1 (event types), T2 (monitor string) | T3 removes the SQL that moves to `goal_writes.py`, and adds the monitor string to the strings the API refuses |
| `apps/workers/…/config.py`, `safety.py`, `jsonlog.py`, `cli.py`, `faults.py`, `fault_inject.py`; `tests/workers_testkit.py` | T5 | T6, T8 | T5 first delivers one small commit with the names for all processes (settings, log keys, fault points). T6 keeps its command functions in its own modules |
| `tests/ci/test_ci_checks.py` and the other test files there | T9 | T2, T7b | The check program belongs to T2 or T7b, its test row to T9. `check_gate_report.py`, `check_frozen_records.py` and `check_question_ids.py` belong to T9 as well |
| `tests/fixtures/s02_scratch.sh`, `fi_stack.sh` | T9 | T2 | T9 adds the monitor password after T2 |

For T1, T2 and T3 this leaves **no common file**. The names they share are fixed here: events `goal.planning_started`, `goal.failed`; reasons `workflow_started`, `deadline_passed`; actor `goal-workflow`; role `revenueos_monitor`; string `REVENUEOS_MONITOR_DATABASE_URL`; table `goal_operations`; revision `0004`.

**Interface of `goal_writes.py`** (T3 delivers, T4 uses): `change_status(conn, tenant_id, goal_id, from_status, to_status, row_version, interrupted_status) -> bool` and `write_event(conn, row)`, where `row` has the column names of `domain_events`. It does not import the contracts package; the caller builds the row from the envelope.

`temporalio` may be imported only in `packages/orchestrator` and `apps/workers`; the domain and API code never import it (blueprint §15.2, S03-SEC-56). No new directory under `infra/`.

**S04 can use without change:** operation keys, the lock-and-check transaction, parking, the replay test. It adds `planning → running`, `blocked`, longer activities with a heartbeat, and its own queue.

## 14. Probes

2026-12-25, `temporalio` 1.38.0, Python 3.13.18, image `mirror.gcr.io/temporalio/temporal:1.10.2` (digest as in `docker-compose.yml`), PostgreSQL 17.12 with the repository's migrations 0001 to 0003 and a scratch `goal_operations` table. The prototype differs from this design in four points: shorter timers, the operation key in one text column, a stored signal version instead of `dirty`, and a forged workflow that parks instead of ending. All containers and volumes of the probes were removed. Scripts are not part of the repository.

**A. Activity worker killed (SIGKILL), new worker started.** Six runs. The last column is the highest attempt.

```
planning:before          exit -9 goal ('planning', 2) operations {'planning': 1, 'step': 3} … 'start_planning': 2
planning:before_commit   exit -9 goal ('planning', 2) operations {'planning': 1, 'step': 3} … 'start_planning': 2
planning:after_commit    exit -9 goal ('planning', 2) operations {'planning': 1, 'step': 3} … 'start_planning': 2
step:before              exit -9 goal ('planning', 2) operations {'planning': 1, 'step': 3} … 'synthetic_step': 2
step:before_commit       exit -9 goal ('planning', 2) operations {'planning': 1, 'step': 3} … 'synthetic_step': 2
step:after_commit        exit -9 goal ('planning', 2) operations {'planning': 1, 'step': 3} … 'synthetic_step': 2
```

Events in all six: `['1:goal.created', '2:goal.planning_started']`.

**B. Workflow worker killed while steps run**

```
while down {'planning': 1, 'step': 2} after {'planning': 1, 'step': 3} {'read_goal': 1, 'start_planning': 1, 'synthetic_step': 1}
```

**C. Repeated calls, cancel, late event**

```
['ok fa1160', 'ok fa1160', 'ok fa1160', 'ok fa1160']
workflow result cancelled
late event after close: already_started
reconciler start, FAILED_ONLY, after a completed run: already_started
```

**D. Pause during a step, signal never sent; then resume.** **E. Deadline**

```
no signal: goal ('paused', 3) {'planning': 1, 'step': 1}
resumed: ('planning', 4) {'planning': 1, 'step': 3} ['1:goal.created', '2:goal.planning_started', '3:goal.paused', '4:goal.resumed']
result failed ('failed', 3) ['1:goal.created', '2:goal.planning_started', '3:goal.failed']
```

**F. Suspended tenant, foreign goal, forged ID**

```
suspended tenant: ('accepted', 1) {}
tenant 2 with tenant 1's goal: goal_not_found
forged workflow ID: {'parked': True, 'seen': 0, 'status': 'unknown', 'step': 0} goal ('accepted', 1) {}
```

**G. Terminated, then started again.** **H. Server killed and started with its volume.** **I. Server frozen.** **J. Server and volume removed**

```
relay call: already_started | reconciler call: ok b6e48b
{'parked': False, 'seen': 2, 'status': 'planning', 'step': 3} {'planning': 1, 'step': 3} ['1:goal.created', '2:goal.planning_started'] ('planning', 2)
start while down: RPCError 14 6.0s
start while down: RPCError 14 8.9s
goal ('planning', 2) {'planning': 1, 'step': 3} run 87cc28 RUNNING
start while frozen: RPCError 1 4.0s
workflow gone: RPCError NOT_FOUND
reconciler: ok 7b1016
('planning', 2) {'planning': 1, 'step': 3} ['1:goal.created', '2:goal.planning_started']
```

**K. Error text and size**

```
no interceptor   | marker in history: 3 | stack trace: True
with interceptor | result: activity error: IntegrityError: activity_failed | marker in history: 0 | stack trace: True
3 MB result: activity error: PayloadsTooLarge: [TMPRL1103] …
start input 300000 accepted
start input 3000000 RPCError Blob data size exceeds limit.
```

**L. Versions, continue as new, sandbox, limits**

```
replay v1 ok
replay bad NondeterminismError …
replay patched ok
bad code live: status RUNNING
rolled forward: patched
rollback: old code on a patched history: NondeterminismError …
continue as new: run 3 saw no signal
same ID after continue-as-new and end: already_started
sandbox: ['Cannot access datetime.datetime.now.__call__ from inside a workflow. …'] RUNNING
query without worker: RPCError Timeout expired 3.0s
hard cap: TimeoutError 4.0s
```

**M. Database side**

```
v1 to delivery_probe: True
v2 to workflow_starter: Rejected predecessor_missing
monitor, no tenant context: goals 2|2 events 3
SELECT original_intent FROM goals -> ERROR:  permission denied for table goals
SELECT payload FROM outbox_events -> ERROR:  permission denied for table outbox_events
UPDATE goals SET status='failed' -> ERROR:  permission denied for table goals
pause done while the step holds the row: []
pause after the step's commit: 1 row, after release: True
app grants by default: ['INSERT', 'SELECT', 'UPDATE']
S02 relay with one new app grant: exit 3 … "msg":"role differs from the catalog"
```

**N. Signal limit, no worker, then a worker** (second round of probes, after the review)

```
signals accepted without a worker: 10000
relay call at the limit: RPCError INVALID_ARGUMENT exceeded workflow execution limit for signal events | 4 ms
another goal: ok 9f6346 | 7 ms
before worker RUNNING 10002 a7695f
new run after 1.4s RUNNING d84c11 history 3
relay call after: ok d84c11 | 9 ms
```

**O. The refusal statement as the relay role, on the real 0003**

```
wait of 3600 s: 42501 new row violates row-level security policy "outbox_events_relay_bounded_wait" for table "outbox_events"
20 refusals as the relay role, attempts at each claim: [1, 2, 3, 4, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5, 5] quarantined: None stored: 4 workflow_refused
claims that never end, in a row, until the sweep quarantines: 4
```

**P. Foreign workflow, operator steps, cancel from outside**

```
monitor sees: Foreign nowhere RUNNING
monitor start while it is open: already_started
monitor start after terminate: started 741360
monitor start after a completed foreign run: already_started
cancel from outside: CANCELED | monitor: started dd9ff9
```

**Q. Cancel with a quarantined first event**

```
API's cancel statement on a goal with a quarantined first event: rows 1 status cancelled
relay exit 5 deliveries []
```

**Not probed:** the image in hosted CI; many goals at once; a start after the 24 hours; Temporal under real load; licence and `pip-audit` result of the four new packages (`temporalio`, `protobuf`, `nexus-rpc`, `types-protobuf`).

## 15. Orchestrator defaults

Chosen as the restrictive reading. They hold unless somebody objects.

| ID | Default |
|---|---|
| OD-1 | Activities use the app role; no new string for them. A role of their own is due with SR-83 |
| OD-2 | One queue, two worker processes. Other queues with their stages |
| OD-3 | `workflow_starter` replaces `delivery_probe`; still exactly one consumer. Confirmed by the security reviewer for S03 (review §1.1) |
| OD-4 | System transitions are recorded in the ledger, not in `audit_log` |
| OD-5 | A person decides about pause, resume and cancel; the system never cancels a goal |
| OD-6 | Readiness also checks the schema revision (Q-172) |
| OD-7 | Neither a Temporal outage nor a refusal by Temporal quarantines an event; technical trouble never fails a goal |
| OD-8 | The monitor may start a missing workflow; it never ends one and never writes to the database |
| OD-9 | Only loopback Temporal, only `local` and `test` |
| OD-10 | Patches and replay instead of worker deployment versions |
| OD-11 | SR-102 (one tenant slows other tenants' retries) stays open until before the pilot profile |
| OD-12 | In S03 no patch branch and no history file is ever removed (§10). How old ones are retired is decided in S10 |

### 15.1 Where this text differs from the review

| Change | Here | Reason |
|---|---|---|
| (a) "up to 1 hour between attempts" | At most 300 s | The database refuses more (SR-85 policy, P). Widening that policy for this would weaken it |
| (a) list of the first group | CANCELLED added | A frozen server gave this status (P). Without it, an outage would be counted per event |
| (a) "Quarantine stays for part A only" | Also for the S02 sweep | It stops an event that kills the relay every time. A refusal cannot get there |
| §1.11, point 7: "that goal can then not even be cancelled" | "The goal can still be paused or cancelled, but … no work ever starts on it" | A cancel is one API transaction and does not look at the outbox. With a quarantined first event, the API's own UPDATE changed one row and the goal was `cancelled` (P, §14 Q). Only the *delivery* of the cancel event is held |

For the reviewer's test list: S03-SEC-33 needs CANCELLED in its first group. S03-SEC-39 asks for a published event without an inbox row "made by the relay role directly"; the receipt constraint of 0003 refuses that, so the test must first drop the constraint in a throwaway database.

## 16. Points for the owner

| # | Question | Recommendation | Alternative, and what follows from it |
|---|---|---|---|
| 1 | May the new monitor have its own read-only database access (`REVENUEOS_MONITOR_DATABASE_URL`, role `revenueos_monitor`), which sees IDs, states and times of all tenants but no content? The monitor may also start a missing workflow; it never ends one and never writes. (D-27 asks for your dated section before the migration) | Yes | No: then only a check started by hand finds held events and lost workflows, and SR-85 stays open |
| 2 | Should the goals of a suspended customer stand still until the customer is active again? (D-50) | Yes | Go on working: then the system acts for a customer who is suspended |
| 3 | May a goal that was paused before its work started be resumed? (D-28) | Yes, back to `accepted` | No: such a goal can only be cancelled and entered again |
| 4 | Should a goal become `failed` when its deadline passes, also while it is paused? | Yes | Leave it open: then goals can stay open for ever |
| 5 | Is it right that no goal is shown as `completed` in S03, because no real work is done yet? | Yes, it stays in `planning` | Show test goals as completed: nicer to look at, but it reports a success that did not happen |
| 6 | May the known exception for three upload-size tests (D-52) also hold for S03? | Yes. The end date moves from the S03 gate record to the S04 gate record (`EXPIRES_AT_STAGE` in `tests/revenueos_gate.py`) | No: then the S03 gate cannot pass before a proxy in front of the API exists |
| 7 | Should it stay forbidden to release a quarantined event? (D-49) A quarantined event also holds back all later events of the same goal. The goal can still be paused or cancelled, but if its first event is held, no work ever starts on it. With the fix of SR-116, Temporal trouble can no longer cause this | Yes, for S03 | Allow it: then a release command with its own rights and audit must be built now |
| 8 | Is the goal's own version number enough as the position in its event list? (D-31) | Yes, no extra counter | Extra counter: more to build now, useful only when other things than goals write into the same list |

**Answered on 2026-12-26.** The owner accepted all eight recommendations (`docs/decisions/S03-ratified.md`): 1 = D-53, 2 = D-54, 3 = D-55, 4 = D-56, 5 = D-57, 6 = D-58, 7 = D-59, 8 = D-60.

**Proposed question IDs** (the register is not edited here; they must be registered before this file is committed, or the question-ID check fails). Existing questions that open again: Q-140 (point 3), Q-142 (8), Q-160 (7), Q-161 (2), Q-172 (OD-6), Q-173 (6).

| New ID | Question |
|---|---|
| Q-175 | Monitor role and string (point 1) |
| Q-176 | What happens at the deadline, also while paused (point 4) |
| Q-177 | Final state of a synthetic goal in S03 (point 5) |
| Q-178 | When does the activity worker get its own role? (OD-1; with SR-83) |
| Q-179 | Do system transitions need an audit row besides the ledger event? (OD-4) |

## 17. Open risks

1. The dev server has no login and one process. S03 proves recovery logic, not a production setup (OPEN-04).
2. The kill tests need real waiting time, because the time-skipping server is not available. The gate becomes slower. Not measured.
3. The relay process now also has network access to Temporal, besides its two strings (SR-83).
4. The monitor is a new view across tenants, and nobody watches the monitor.
5. A goal that is resumed or a tenant that is active again can wait up to one hour if the signal is lost or does not exist.
6. `temporalio` is a 48 MB native package. Its supply-chain check has not been run.
7. **UNVERIFIED after T5 (2026-12-26):** (a) an event refused at the signal limit is delivered within 300 s once a workflow worker runs (S03-SEC-23 b). The T5 test ended the workflow instead of starting a worker. (b) The relay while the database is away (S03-SEC-32). A database lost during a delivery can cost the claimed events one attempt, because they cannot be given back then.
