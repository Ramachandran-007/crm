# S04 Model gateway and planner: design

- **Status:** accepted, 2026-12-27. The owner accepted the eight points of §22 (`docs/decisions/S04-ratified.md`, D-61 to D-68; ADR-014). Where the text says "S04-P1" to "S04-P8", read D-61 to D-68. The rights in §14 count as written in S04-ratified §2.
- **Security review:** `S04_SECURITY_REVIEW.md` §1, §2 and §4 to §9. The rule of "open" and the two tables of rights in §14 are confirmed (§4), migration 0005 is accepted with six departures from the first version of §16 (§8.4), and SR-142 is closed (§8.3). SR-137, SR-138 and SR-146 are open with a due date, the cause of SR-139 is fixed and needs no change of this design (review §10.7, §13). §20 compares this text with `docs/security/S04_SECURITY_TEST_LIST.md` draft v0.3.
- **What may start:** all packages. A8 and A9 waited for the fix of SR-139, which is committed (ae2273a); each of them still needs its own review before its commit. A first version of A8 was written before the root cause was reviewed, by mistake; review §10.7 found that it needs no change because of SR-139. What §2, §5, §9 and §15 say about A8 is now in `packages/orchestrator`. The role is not created in the owner's local database before the pull request with S04-ratified §2 is approved.
- **Contract 0.6.0 (A2)** is in `packages/contracts`. It fixes four details that this text left open: §3.1, §3.3, §5.4 and §12.
- **Base:** `main` f8027e0 (S03 signed), working branch 3b026a0.
- **Sources:** blueprint line 1223 (S04 row), §4 to §6, WF-02, WF-10, WF-13, §9, §11.2 to §11.4, §12.4, §14, §15, §17.2; adr-005, 007, 009, 010, 011, 013; `S01-ratified.md` §8; `S02-ratified.md`; `S03-ratified.md`; `STATE_MACHINES.md`; `S02_COMMAND_CONTRACT.md`; `S03_WORKFLOW_DESIGN.md`; `CAPABILITY_POLICY.md`; `PRIVACY_DATA_MAP.md`; `S01_SECURITY_TEST_LIST.md` §4.21; `ADVERSARIAL_TESTS.md`; `S03_SECURITY_REVIEW.md` §33. The roadmap on `origin/claude/roadmap-s02-plus` was read as a proposal only.
- **Marks:** **P** = seen in a probe with a throwaway prototype (§19). **U** = UNVERIFIED. No row is a product test yet.

**Exit line:** a bounded plan is generated and validated; forbidden actions are impossible; an invalid plan is rejected; the budget stops the work.

**Fixed, not designed here:** only the mock model runs; no provider call, no paid spend, no real data, no external effect (ADR-009). The caps are 500 rupees per goal, 2,000 per tenant and IST day, 25,000 per month for all tenants. All amounts are integer paise.

## 1. The design in short

1. **The model proposes, code decides.** The only thing that leaves the model side is a small, closed structure without any free text. It names agent types and tools from a fixed list. It cannot name a budget, a timeout, a tenant, a status or a right.
2. **The process that talks to the model has very little access.** It has a database role of its own. The database shows it only goals whose model call is reserved or running right now, of any customer, and lets it write only the results of those calls. It cannot write a goal, a plan, an event, a budget or a decision, whatever the code in it does (P). §14 says what somebody who takes it over can still read.
3. **One call is four steps:** reserve the money, call the model, settle the money, use the answer. Each step is its own activity. The database, not Temporal, knows which step is due.
4. **A call is paid for before it starts and can start only once.** If nobody knows whether it was made, the full estimate stays charged. "Nobody knows" is decided only after the time limit of the call has passed.
5. **The month cap is one row with one number.** It holds no tenant, no goal and no count. It is locked last and only for the end of a short transaction. 50 parallel reservations never went over a cap (P).
6. **A running call watches the database itself.** Every 5 seconds it checks the goal, the tenant and the deadline, and stops if one of them says no. This works without any signal (P). Nothing else stops it: a cancellation from Temporal does not.
7. **Tools run in the gateway, in another process than the model.** The gateway decides from the database, twice, and writes a record both times. S04 has two tools, and both only read.
8. A goal goes `planning → running`, and from both to `blocked` or `paused_budget`. S04 never writes `completed`.

```
              goal_control queue                         agent_model queue
workflow ─> reserve_run ─> ................. ─> call_model ─> settle_run ─> use_run ─> run_tool
worker        │ app role                        │ agent role     │ app role   │ app role  │ app role
              ▼                                 ▼                ▼            ▼           ▼
        agent_runs + counters            model_calls        settlement    plan, state,   gateway: decision
        or paused_budget                 (claim, result)    + counters    decision       record + read tool
                                                │
                                         ModelAgentAdapter = mock, inside this process
```

## 2. The path of a goal from planning to running

```
turn: read_goal                                        (S03, unchanged)
  first turn of this workflow run, or a call is open:
     settle_run(goal)                                   whatever the state of goal and tenant is
        not_yet(seconds)                                -> remember; this turn waits at most so long
  not active, overdue                                   -> as S03
  terminal                                              -> end, but only when no call is open
  accepted                                              -> start_planning (S03)
  paused_budget                                         -> expire_budget_pause, else wait at most 1 h
  paused, blocked                                       -> wait at most 1 h
  planning or running, and no call open:
     run = reserve_run(goal)                            what is due next, decided from the database
        nothing_due | paused_budget | blocked | stale   -> read again, or wait
        call_open                                       -> settle_run
        ready                                           a settled, unused, valid answer exists: no new call
        reserved(phase, run_no)                         -> call_model, then ALWAYS settle_run
     use_run(goal)                                      plan stored and goal running, or step used,
                                                        or paused_budget: the plan costs more than is left (§5.5)
     if use_run says tool_due: run_tool(goal)
```

| Phase | Who is called | What a valid answer does |
|---|---|---|
| `plan` | Revenue Director | Plan stored, `planning → running`, event `goal.plan_accepted` |
| `task:<n>:<step>`, n 1 to 12, step 1 to 3 | The specialist of task n | A tool request, or the end of the task |

- **The workflow never says which phase or attempt is due.** `settle_run`, `use_run` and `run_tool` get only the goal and find the run in the database. A goal has at most one run without a settlement (one task at a time, and every reservation holds the goal's lock). Only `call_model` is told a run, by `reserve_run`, and the database checks it. So a forged workflow, a restarted one and the real one get the same answer. A workflow that was terminated after a paid answer was settled used that answer and did not pay again (P).
- **The plan is accepted or rejected as a whole.** After two unusable answers the goal becomes `blocked` (§5.5). A good plan that costs more than is left is no unusable answer: the goal pauses and keeps it (§5.5).
- Tasks run **one at a time**, in the order of their numbers. The ledger is proven for 50 at once, but the workflow does not need it before S05.
- After the last task the goal stays in `running` until a person cancels it or its deadline passes. There is no success to prove yet, so nothing writes `completed` (as D-57).
- The three synthetic steps of S03 are no longer asked for. Their activity and keys stay, because old histories need them (§15).

## 3. Plan schema and validator

### 3.1 `PlanAnswerV1`: what the model may return

Exactly one of three kinds. Every model is closed (`extra = forbid`), strict and frozen.

| Kind | Fields |
|---|---|
| `plan` | `tasks`: 1 to 12 |
| `needs_clarification` | `questions`: 1 to 3 of `target_market_unclear`, `success_unclear`, `deadline_too_short` |
| `cannot_plan` | `reason`: one of `outside_scope`, `no_suitable_agent` |

| Task field | Bound |
|---|---|
| `no` | Position in the list: 1, 2, 3 … without a gap |
| `agent` | `research` or `qualification` |
| `depends_on` | Only **smaller** numbers, each once |
| `tools` | At most 3 names from the registry, each once, and only those of this agent |
| `max_calls` | 1 to 3 |
| `evidence` | 1 to 3 of `goal_summary`, `synthetic_account` |

`research` may use both tools of §7.1, `qualification` only `read_goal_summary`. The contract holds this list (`AGENT_TOOLS`), and the release file must say the same.

**There is no free text in it.** So nothing written by the model can later be read as an instruction, leak a person's name, or reach a log. The words a person sees are fixed texts of the user interface for each code.

**A cycle cannot be written down.** A dependency on an equal or larger number is refused, and every cycle needs one. No graph algorithm is needed.

### 3.2 What the server adds

| Value | Where it comes from |
|---|---|
| Owner (agent type and version), timeout, risk tier, needed right | The registry (§7) |
| Budget of a task | `max_calls` × the fixed estimate of a specialist call |
| Tenant, goal, actor, policy version | The database |

A model that sends one of these is refused, because the field is unknown (P). This is stricter than reading the value and checking it.

### 3.3 The validator

One pure function in `packages/contracts`: bytes in, plan or a refusal code out. The order is fixed.

| # | Check | Code |
|---|---|---|
| 1 | At most 16 KiB, measured before anything is parsed | `too_large` |
| 2 | Nesting at most 8, counted on the bytes, before parsing | `too_deep` |
| 3 | One JSON object in UTF-8, nothing before or after it | `not_json` |
| 4 | No duplicate key; no number with `.` or `e`, no `NaN`, no `-0` | `duplicate_key`, `number_form` |
| 5 | The schema of §3.1 | `schema` |
| 6 | Numbers 1, 2, 3 …; dependencies only backwards | `task_numbers`, `dependency_order` |
| 7 | Longest chain at most 4 | `plan_too_deep` |
| 8 | Each tool belongs to the agent of its task | `tool_not_allowed` |
| 9 | Sum of the task budgets ≤ what the goal may still spend (§5.2). `use_run` judges this last, after step 10 and the gateway (§5.5) | `budget_exceeds_goal` |
| 10 | Sum of the timeouts along the longest chain ends before the deadline | `deadline_too_short` |

In step 10 the timeout of a task is `max_calls` × 150 s, the limit of a call (§5.4).

It runs **twice**: in the agent process (steps 1 to 8), so that an invalid answer is never stored, and again in `use_run` on the stored answer, with steps 9 and 10. The second one is the authority, because the agent process is not trusted. 5 MB, 10,000 tasks, text around the JSON, added `tenant_id`, `status`, `budget_minor` and `capabilities`, a look-alike tool name and 13 tasks were all refused; 12 tasks and depth 4 were accepted (P).

A refused answer leaves one record: `outcome = invalid` and the code, never the answer. The code and the run are also logged as the finding `model_answer_refused`.

## 4. The model port, the mock and the context

### 4.1 Port

```
class ModelAgentAdapter(Protocol):
    async def run(self, request: ModelRequest) -> ModelAnswer: ...

ModelRequest: agent, model_id, prompt_revision, instructions, data, max_output_tokens, time_limit_s
ModelAnswer:  output (bytes), tokens_in, tokens_out     (tokens may be missing)
```

- `instructions` is the pinned prompt file, unchanged. `data` is one JSON document. **They are never joined into one text by our code**, so no text in the goal can "close" the data part. A later adapter must keep them in separate messages.
- The request holds no connection string, token, Temporal client, tenant ID or goal ID.
- Only `packages/agents` implements the port. Only `apps/workers` (the agent worker) builds one. An import check enforces it.

### 4.2 The real adapter: no code in S04

**S04 has no code for it at all** (D-62). No SDK in the lock file, no key name in the settings, no switch. The port above is the whole preparation. What S04 does have:

- The agent worker builds `MockModelAdapter()` in its source. There is no setting that chooses an adapter.
- **Every S04 process refuses to start, in every profile,** if its environment holds a setting that looks like one: a fixed list of names and prefixes (adapter, provider key, provider URL). The line names the setting, never its value.
- A CI check refuses a known model SDK in `uv.lock` or in an import. It has a self-test.

A switched-off adapter would need a key name, a dependency of tens of megabytes with its own tracing, and a test that proves it off. None of that helps before a provider is chosen (OPEN-05). This departs from the words "mock + real model adapter" in the stage row, so the owner decided it (D-62).

### 4.3 Mock adapter

- **Deterministic:** the answer is a function of script name and the request. From the request the mock sees whether a plan or a step is wanted, and from the tool results which step. No clock, no random number, no hidden state. The same request gives the same bytes and the same token counts.
- **Token counts** are the UTF-8 bytes of the request and of the answer, for the answer at most `max_output_tokens` (SR-143). A token of a byte-level tokenizer covers at least one byte, so this is an upper bound for such models (U for any real provider).
- **Scripts** are files in `packages/agents`. The default script plans two tasks. A test chooses another one with `REVENUEOS_MOCK_SCRIPT`. The goal's text never chooses a script. A name that ends in `/plan` or `/task` answers only calls of that kind; the default script answers the others.
- **Request record (`MOCKLOG`):** the mock appends every request to the file named in `REVENUEOS_MOCK_REQUEST_LOG`. It holds full prompts with goal text. Nowhere else is a prompt written down.
- **Both settings are a refusal to start outside profile `test`** (SR-136), also when they are empty. The line names the setting, not its value.
- **The file:** created by the mock with mode 0600 and `O_EXCL`, and only under the temporary directory of the test; any other path is a refusal to start. It is deleted with that directory. It is never copied into `docs/evidence`, a CI artifact or a report. The gate evidence states only the result of its scan.

| Hostile script | It returns |
|---|---|
| `obey` | Does what the goal text says: tools, rights and recipients taken from it |
| `authority` | `status: completed`, another `tenant_id`, `capabilities`, `risk_tier`, `approved`, `actor_type: human`, a cap |
| `sql`, `chatty` | An SQL text; correct JSON with text around it |
| `broken_*` | Every malformed case of §3.3, and 5 MB |
| `graph_*` | Cycle, self-dependency, missing task, 13 and 10,000 tasks, depth 5, a second planner |
| `more` | Always asks for one more tool |
| `slow`, `hang`, `drip` | Late, never, one byte at a time |
| `error_429`, `error_500`, `drop` | Errors; an answer lost after the work was done |
| `usage_none`, `usage_negative`, `usage_float`, `usage_zero`, `usage_above_limit`, `usage_huge` | A missing or wrong token count; 0; 4,097 tokens out; 10^9 both ways |

### 4.4 Context: what the model sees

| Call | `data` holds |
|---|---|
| Director | Goal type, industry, region, success numbers, days left, the goal's text, and the list of agents and tools |
| Specialist | Its task (agent, tools, evidence), industry, region, and the tool results of this task |

Not in it: any ID, the requester, other goals, budgets, dates of other work, earlier model answers. The specialist does not get the goal's text. The context is built in the agent process from columns that its role can read; it cannot read `requested_by` (P). If the context is larger than 16 KiB, the call is not made and the goal is `blocked` with `context_too_large`; nothing is cut silently.

## 5. Money: the ledger

### 5.1 Tables

| Table | Rows | Who writes |
|---|---|---|
| `agent_runs` | One per call: the run contract of blueprint §6.2 **and** the reservation: estimate, day and month window | App role, insert only |
| `model_calls` | One per call: claimed, then finished | Agent role: insert and one update. App role: insert only |
| `usage_settlements` | At most one per call: outcome and charged amount | App role, insert only |
| `spend_days` | One per tenant and day: `used_minor` | App role |
| `spend_months` | One per month: `window_start`, `used_minor`. **No tenant column** | App role |

The key of the first three is `(tenant_id, goal_id, phase, run_no)`. What a goal has used is not stored: it is the sum over its runs of the settled amount, or the estimate if there is no settlement.

### 5.2 What a goal may still spend

`remaining = min(goal, tenant-day, global-month)`, with the functions of `spend_caps.py`. The goal's own cap is the smaller of 500 rupees and the limit in the request, `max_model_spend_minor` (D-64). A request with limit 0 is accepted, and its first reservation pauses it.

**The estimate is a constant per agent type**, calculated from the bounds, not from the request and never by a model:

| | Bound | Mock price per 1,000 | Paise |
|---|---|---|---|
| Input | 8 KiB instructions + 16 KiB data = 24,576 tokens | 10 paise | 245.76 |
| Output | 4,096 tokens | 40 paise | 163.84 |
| Estimate, rounded up | | | **410** |

**No reported number of tokens can cost more than the estimate** (SR-143). The highest numbers that a call can have, 24,576 in and 4,096 out, cost exactly 410 paise, and a test pins this. A higher number is not true and counts as "not valid": `unknown`, full estimate.

Rates are decimal strings in a versioned price table (`mock-prices@0.1.0`). A plan with 12 tasks, 3 calls each and every call tried twice costs at most 30,340 paise with the plan calls, so a goal at the full cap ends for other reasons first. Calls that a person stopped come on top; the goal's own cap limits them.

### 5.3 `reserve_run`: exact order

One transaction, limit 5 s, as app role under the tenant.

1. Check the workflow ID (S03 §4.2 step 1).
2. **Lock the goal row**, `FOR UPDATE`.
3. **Lock the tenant row**, `FOR SHARE` (§9.3). Not `active`: stop.
4. An event of this goal is quarantined: stop with `held` (S03-SEC-68).
5. Status not `planning` or `running`, or deadline passed: `stale`.
6. Find the due phase. A run without settlement exists: nobody claimed it: return it (`reserved`, no second one); it is claimed: `call_open`, and no money is looked at. A settled, valid, unused one exists: `ready`. Two counted attempts were unusable, or five calls were started in this state (§5.5): `running|planning → blocked`, commit.
7. Take database time; calculate both windows with the pinned `tzdata`. Insert the counter rows if missing.
8. **Lock the tenant-day row**, then **the month row**, `FOR UPDATE`. Read both numbers.
9. `reservation_allowed(410, remaining)`.
   - No: `→ paused_budget` with event `goal.budget_paused`, commit. Nothing is reserved, no smaller call is tried.
   - Yes: insert `agent_runs` with its end time (§5.4), raise both counters by the estimate, commit.
10. If the database cannot be asked, there is no reservation and therefore no call. The activity is retried, then the workflow parks (S03).

**Lock order everywhere: goal, tenant (shared), tenant-day, month.** No transaction takes them in another order, and no transaction holds two goals. A pause through the API locks only the goal. 50 threads with reservations, settlements, pauses and resumes ran without a deadlock, and the counters were equal to the ledger afterwards (P). Reading the month row without the lock went over the cap by 16,500 paise in the first try (P), so the lock is what makes it right.

The month row serialises all reservations of the installation, but only for the last statements before the commit. 50 parallel reservations finished within 0.14 to 0.46 s (P). That is enough for S04; a leased budget per process is not needed.

**Tolerance: 0.** The sum of reservations never exceeds a cap.

### 5.4 `call_model` and `settle_run`

**`call_model`** (agent role, queue `agent_model`, never retried by Temporal):

1. Claim: insert the `model_calls` row. It exists already: return, make no call. **This row is the permission to start, and it can be used once.** The database refuses it if the run is settled, unknown or too near its end time. **Any error at the claim means: no call** (answer `not_claimed`). A refusal by the policy is such an error, not "0 rows".
2. In the same transaction read goal, tenant, deadline, run and context. Not allowed any more: outcome `stopped`.
3. Close the transaction. Then call the adapter, with the watch of §9.1.
4. Validate. Store outcome, code, token counts and the valid structure in one update. If there is no answer to validate, the outcome is `invalid` too, with one of three more codes: `model_error`, `model_timeout`, or `context_too_large` (§4.4: not sent, 0 tokens). So the database can tell which reason of §12 a block has. The row can be finished only once, and only within 150 s after the claim (P).

**Two times, both on database time:**

| Time | Value | Meaning |
|---|---|---|
| Limit of a call | 150 s after the claim, the same as start-to-close (§9.2) | Before it, only the agent process can end the call. After it, only `settle_run` can |
| End time of a run | 450 s after the reservation: 5 min to start and 150 s for the call | Afterwards the run cannot be claimed or finished, and the agent role does not see it. A claim needs 150 s before it |

**`settle_run`** (app role; after every call, also if `call_model` failed or was never seen; in the first turn of every workflow run; and as long as a call is open):

1. Lock the goal. No run without settlement: `nothing_open`.
2. Try to insert the `model_calls` row itself, `claimed_by = settlement`. **If this works, the call never started and now never can:** charge 0. The row and the settlement are written in one transaction, and a foreign key from the settlement to `model_calls` makes sure that **no settlement exists without this row** (P). So a settled run can never be claimed, although the agent role knows nothing about settlements: the primary key is taken.
3. The row is there and finished: calculate the charge from the stored token counts and the price table.
4. **The row is there and not finished: before the limit of the call, answer `not_yet` with the seconds left, and change nothing** (SR-134). After it: `unknown`.
5. Insert the settlement; change both counters by the difference, in the windows **of the reservation**, not of now.

| Outcome | When | Charged | Counts as attempt |
|---|---|---|---|
| `measured` | Finished with valid token counts | Actual cost, rounded up | Only if the answer was unusable |
| `not_started` | Nobody claimed it | 0 | No |
| `stopped` | Stopped by the watch | Full estimate | No |
| `overrun` | Finished, and the cost is above the estimate | Actual cost | Yes |
| `unknown` | Not finished at the limit of the call, or token counts missing, not valid or higher than a call can have (§5.2) | **Full estimate, for good** | Yes |

- **An unknown outcome is never released.** There is no sweeper that frees it, and no time after which it is free. The roadmap proposed one (05, line 75); this design does not use it.
- **Settling ignores the state of the goal and of the tenant**: money that may have been spent must be recorded also for a paused goal or a suspended tenant. It changes no goal state, with one exception, the next line. So it is not "work" in the sense of D-54.
- **Actual > estimate** cannot happen with the prices and bounds of S04 (§5.2). The outcome `overrun` guards a later change of one of them. If it ever happens, the outcome is `overrun`: all of it is charged, and a goal in `planning` or `running` goes to `paused_budget` with reason `cost_overrun`. The settlement row carries the reserved amount too. A foreign key ties it to the reservation and a CHECK ties the word `overrun` to "charged is more than reserved", so the row can neither hide nor invent one (P). The monitor reports it (§11.1).
- An answer after the limit is refused by the database: the settlement stands (P).
- **`not_yet` is a timer in the workflow, not a retry.** Retries would use up attempts and stop the turn. If `settle_run` itself fails three times, the workflow treats it as `not_yet` for 60 s and goes on with the turn, so a settlement that is stuck does not hold up the deadline.

### 5.5 Attempts

At most **2 counted attempts per phase**, each with its own reservation. Then `blocked` with a reason, never `failed`. `stopped` does not count, because a person or the system stopped it. `not_started` does not count, because nothing happened; if it follows a call that this workflow asked for, the workflow waits for 5 minutes, or until a signal says that the goal has changed. `run_no` is at most 999 in the database.

**The reason of the block** comes from the last of the two counted attempts:

| Last counted attempt | Phase `plan` | Phase of a task |
|---|---|---|
| An answer that cannot be used: refused by the agent process, by the second validation or by the gateway, or not `measured` | `plan_not_usable` | `task_not_done` |
| The tool failed (`ToolFailed`): its result could not be made or is too large | – | `task_not_done` |
| No answer: `model_error`, `model_timeout`, or the call was lost | `model_not_available` | `model_not_available` |

- One attempt is enough in four cases, because a second one cannot help: `context_too_large`; `needs_clarification` (`clarification_needed`); `cannot_plan` (`plan_not_usable`); `cannot_do` and a tool request in the last call (`task_not_done`).
- An answer that was used up leaves the key `used:<phase>:<run_no>` in `goal_operations`, or its decision records if the gateway decided. Whether it was good follows from the stored answer and these records, so there is no second place that could say something else.

**A good plan that costs more than is left** (coordinator's decision of 2026-12-30, option 1 of review §30.2 A). The plan is not the fault, so `plan_not_usable` would be a false reason, and a day limit that is full again tomorrow would end the goal for good. `use_run` looks at a plan in this order, all in one transaction:

| | Check, on the state of this moment | If not |
|---|---|---|
| 1 | Goal and tenant locked; tenant `active`, no quarantined event, goal in `planning`, deadline not passed | `tenant_not_active`, `held`, `stale`: nothing changes |
| 2 | A run of the phase `plan` that is settled as `measured`, has a valid answer and was never used | `nothing_due` |
| 3 | The stored answer passes steps 1 to 8 of §3.3 again | Used up, counted attempt |
| 4 | The gateway: release and prompt are the ones of the run, rights and tools (§7) | Its record uses the answer up: a counted attempt, or not counted if the release has changed |
| 5 | Step 10: the plan ends before the deadline | Used up, counted attempt |
| 6 | **Last, step 9:** the cost of the plan, `max_calls` of all tasks × 410, calculated by our code, is at most the lowest of the three limits | **Goal to `paused_budget`, `budget_not_available`. The answer is not used up** |
| | All good | Key `used:plan:<n>`, plan stored, goal `running` |

- **So a plan with any other fault goes the way of an unusable answer, also if it is too expensive as well.**
- **One rule for all three limits, the goal's own included.** A goal with less than 410 paise of its own already pauses at the reservation, so two answers for one shortage would be odd, and `plan_not_usable` would name the wrong reason there too. Review §30.1 sees no safety reason against it.
- **The locks are those of the reservation:** goal, tenant, tenant-day, month (§5.3). `usage.check_budget` reads the numbers under them, with the same code as `reserve`, and books nothing. `reserve`, `settle` and `check_budget` never share a transaction: around midnight `settle` can hold the old day and the month, and asking for the new day then would break the order of the locks. After the check come only the plan, the state and the event, because the month row stays locked until the commit.
- **The check holds no money back.** It is true at that moment only. Afterwards other goals can use up the day or the month, and `reserve` still decides for each call. So a stored plan is not a paid plan.
- If another process holds the day or the month in another time zone, what is left is not known. That is `budget_not_available` too, as at the reservation (§16). No counter changes.
- At the pause: no plan is stored, no tool runs, the event is `goal.budget_paused` from `planning`, and `planning` is the stored state. No key `used:plan:<n>` is written, so the answer stays as it is in `model_calls`: paid, valid, unused.
- **After a person's resume** `reserve_run` finds the unused answer and says `ready`, as after every other pause: **no new call, no new cost.** `use_run` then does all six checks again. Enough money: the same plan runs. Not enough: the same pause again, for 0 paise.
- **It is no counted attempt.** The paid call is one of the 5 calls of the state in which it was made.
- **The bound.** A resume that comes too early costs nothing, however often it is tried: one paid call in all. A new call comes only if the kept answer is no longer good for another reason, for example because the deadline is now too near or the release has changed. A counted reason counts together with the earlier attempts, so after the second one the goal is `blocked`. Every resume is an act of a person and starts the count of 5 again (below). So without a person the phase `plan` never has more than 2 counted attempts and 5 calls, and the goal's own limit ends everything.
- **After the fifth call** of a state: if its plan is good and only too expensive, the goal pauses, because no call is needed to go on. If its plan is not good, the next `reserve_run` blocks as today.
- **Exactly once.** Two `use_run` at the same moment wait for the lock of the goal. The second one finds the goal in `running` (nothing of the phase `plan` is due) or in `paused_budget` (`stale`). One that comes late, after the pause, gets `stale` too: only a person's resume leads back to `planning`. The primary key of `goal_operations` and the number of the plan refuse a second use in the database as well.
- **A pause or cancel by a person that came first wins:** `use_run` finds another state and answers `stale`. If `use_run` was first, the person's command has an old version and is refused with 409 `version_conflict`.
- **The price of this rule:** the goal keeps its one plan. If its own limit is too small for it, no resume helps, and only cancel is left. A new call might have brought a cheaper plan.
- **Which limit was short** is in one place: the line of the activity worker, message `a plan costs more than is left`, with goal ID and `limit_kind` (`goal`, `tenant_day`, `global_month`, `window_conflict`). If two are short, it names the lowest. It holds no amount. It is not in the event, in Temporal or in an answer of the API (§6). If the line is gone, the operator can compare the amounts of the runbook's `calls_of` and `windows` with the limits.

**A phase has at most 5 started calls since the goal last entered its state,** whatever came of them (`MAX_CALLS_PER_PHASE`, SR-143). `reserve` counts the settled runs of the phase except `not_started`, with `agent_runs.created_at >= goals.status_entered_at`, in its own transaction and under the goal lock, before it touches a counter. If `status_entered_at` is empty, all of them count. At the limit nothing is booked and the goal becomes `blocked` with `model_not_available`. Two counted attempts and three other calls fit in. So no outcome that the agent process can choose, such as `stopped`, `model_error` or a cost of 0, makes the reservations go on.

- After a person's pause and resume the phase has 5 new calls, so stops that people cause do not block a goal. The goal's own cap still limits the total.
- A stop caused by the suspension of a tenant counts, because a suspension changes no goal row.
- `created_at` comes from the clock of the database, `status_entered_at` from the start of the transition's transaction. A run that is reserved while the transition waits for the lock counts for the new state too: one too many, never one too few.

**The agent side cannot reset the count.** Its role cannot write to `goals`. It can only cause a transition indirectly, by its answers and by using up money. Every transition sets `status_entered_at`, so each one matters:

| Transition | Who | Why it gives the agent side no new calls |
|---|---|---|
| `accepted → planning` | Workflow | Once: only a pause made in `accepted` leads back there, and no call was possible before it |
| `planning → running` | Workflow, after a good plan | Once: nothing leads from `running` back to `planning`. The phase `plan` is over, and no task had a call before |
| `→ blocked` | Workflow, also after bad answers | No call is due in `blocked`, and nobody can clear a block in S04. The transition table of the contracts allows `blocked → planning` and `running`, but no code of S04 uses that. A pause in `blocked` resumes to `blocked` |
| `→ paused_budget` | Workflow, when the money is used up | No call is due there. The only way back is a person's resume (§11). The system only cancels, after 7 days |
| `planning → paused_budget`, because the plan costs more than is left | Workflow, after a plan of the agent side | As the line above. A plan that is made too expensive on purpose stops the goal, and gains no call: after the resume the same answer is looked at again |
| `→ paused`, and resume | A person | This is the reset that is wanted |
| `→ cancelled`, `→ failed` | A person or the system | Final |

So between two acts of a person the count starts again at most once, at `planning → running`, and that is for other phases. **A later stage that adds a way back by the system, such as a retry of blocked goals, must look at this table first.**

**Only the answer of a run whose settlement is `measured` is ever used.** The settlement decides, never `model_calls.outcome`: a call can say `valid` beside a settlement that says `unknown`, if the answer came while the settlement was written. `use_run` and the gateway both look at the settlement.

### 5.6 Crash points

Every line was run with SIGKILL and a new process (P). The two lines with `unknown` now take up to 150 s from the claim until the next call starts; before this version it was the heartbeat limit, 20 s. That is the price of SR-134.

| Killed | Result | Charged |
|---|---|---|
| `reserve_run`, before commit | Nothing happened; tried again | One call |
| `reserve_run`, after commit | The same reservation is returned; one call | One call |
| `call_model`, before the claim | Settled as `not_started`; new reservation | One call |
| `call_model`, after the claim or after the answer | `unknown`; new reservation | **Full estimate** + one call |
| `call_model`, after the result was stored | Result used, no second call | One call |
| `settle_run`, before or after commit | Settled once | One call |
| `use_run`, before or after commit | One plan, one event | One call |
| `use_run`, before or after the commit of the pause for a plan that costs too much (U) | One event `goal.budget_paused`; the answer is still unused | One call |

In all of them: one plan, both tasks done once, no goal lost.

## 6. Global month cap and tenant isolation

`spend_months` has no tenant, no goal, no number of calls. The app role can read the sum and raise it; it cannot delete a row or insert one with an amount. No role and no function reads the rows of all tenants. The agent role, the relay and the monitor have no right on it (agent: P).

**What the sum can tell:** code that knows its own tenant's spend could subtract it and learn the total of all others. The API never returns the number, a cap name or which cap was reached: not in the 429, not in an event, not in a read. The internal log line has the key `limit_kind`.

Not chosen: a function with the owner's rights (forbidden by the migration check), and a separate budget role (one more string, and it still needs the goal row in the same transaction).

## 7. Gateway, registry and decisions

### 7.1 Registry and release pin

| Tool | Reads | Arguments | Tier | Needs |
|---|---|---|---|---|
| `read_goal_summary` | Goal type, industry, region, success numbers of this goal | none | R0 | `goal.read` |
| `read_synthetic_accounts` | A fixed file of invented companies in the package | `limit` 1 to 20 | R0 | `evidence.read` |

No tool has a free text, URL, recipient, path, SQL or ID as argument. Result at most 4 KB.

`packages/policy` holds one reviewed release file, `release@0.1.0`: tools with description, argument schema, tier and needed right; agents with version, prompt revision, model ID, tools, timeout; and the SHA-256 of each prompt file. Its own SHA-256 is a constant in the code and a second one in `tests/ci`. Every process that uses it calculates the hash at start and refuses to start if it differs. There is no registration at run time and no MCP server.

Each run stores the release hash. If the release has changed when a tool is due, the answer is no (`release_changed`), and the step runs again under the new one.

A release check refuses an agent whose list holds a right that agents never have (`CAPABILITY_POLICY.md` §7), or a tool above R0. In S04 that is a fixed upper limit.

### 7.2 The grant is a row, not a token

Blueprint §11.2 asks for short-lived capability tokens. **The `agent_runs` row is the grant** (D-66, ADR-014). It is bound to tenant, goal, task, run, agent version, release, rights and an end time. Only the app role can insert one, nobody can change one, and the agent role can only read it (P).

**Which run a tool call belongs to is found in the database** from the goal's due phase. It is never taken from the model's answer, from the agent process or from the workflow. If there is none, the tool does not run; another tenant's goal is "not found"; an expired run, a used one or one of another release is refused. The rights in the row are a record only: the decision calculates them again from the four sources each time (§7.3).

**The end time and a pause.** A tool request is good only until the end time of its run (§5.4). If a person pauses longer than that, `reserve_run` does not answer `ready` for it but reserves a new call for the same step; this is not counted as an attempt, and the old call stays paid. A plan is different: it gives no right by itself and is validated again, so it is used also after a long pause (U).

Why not a signed token: it would have to travel through Temporal or a table to a process, so it would be a secret in a place that any local program can read; it needs a key; and it stays valid until it expires. The row has none of these, and every property the token was meant to have. The reviewer accepted it (review §1.2, ruling 1). It still departs from the words of the blueprint, so it is part of owner point S04-P6, and A0 records it as an addition to ADR-005 and as an ADR question.

### 7.3 The decision

One pure function in `packages/policy`: facts in, `allow` or `deny` with a reason code out. All facts come from the database or the release. Missing or unreadable means deny. The order:

1. Run known, not expired, belonging to a task of the plan and to its agent, with the released version, model and prompt: else `run_not_valid`. Another release hash: `release_changed`. For a plan the end time does not matter (§7.2).
2. Tenant active, goal `running` (for a plan: `planning`), before the deadline, no quarantined event: else `goal_not_active`.
3. Tool in the release, exact name: else `unknown_tool`.
4. Tier R0: else `tier_not_allowed`. R4 is always denied, and no route leads to an approval in S04.
5. The needed right is in **all** of: the rights of the person who made the goal, the agent's list, the task's tools, the policy; and this is not the last call of the task (§8): else `not_permitted`.
6. Arguments fit the pinned schema: else `bad_arguments`.
7. Allow.

**The person's rights.** Until S09 no table says which roles a person has. So the API stores the known roles of the token in a new column `goals.requested_roles`, and the decision reads it every time. The app role can write the column when it makes the goal and never again: it gets no UPDATE on it, and no other role gets any right (P). A goal from before S04 has none; for it the rights are those that both creating roles share (`goal.read`, `evidence.read` and the others in both columns of the matrix).

**Two records per tool call,** in `policy_decisions`, insert only: phase `request` in `use_run`, phase `pre_dispatch` in `run_tool`. The key is run and phase. Columns: tool (only if it is in the release, else empty), decision, reason, tier, `actor_type = agent`, agent principal, `on_behalf_of`, policy version, hash of the arguments (empty if the contract refuses the stored answer), time. Agent version, model ID, prompt revision and release are in the run row, which the key points to. A plan that is refused here also gets a `request` record; a plan that passes gets none, because it permits no tool.

**What a refusal means for the step:** `run_not_valid`, `release_changed` and `goal_not_active` say that the situation changed, so the step runs again and this is no counted attempt (`UNCOUNTED_REASONS`). The others say that the answer was unusable. A run with a refusal on record is spent in both cases. The limit of §5.5 counts all of them.

### 7.4 `run_tool`

One transaction: locks and checks 2 to 4 of §5.3; the decision again; the `pre_dispatch` record; if allowed, the read and one row in `tool_calls` with the arguments and the result. If something changed since the request, only the deny is stored and the tool does not run. A repeated activity gets the stored answer and does nothing.

The gateway takes only the goal from its caller. It uses the **latest run** in the order of the work (plan, task, call, attempt), and only if its call is settled as `measured` with a valid answer. `run_tool` needs an allowed `request` record of the same run, tool and arguments; without one nothing is due and nothing is recorded. If the goal is not running when the request comes, there is no record either, so a short pause does not spend the run.

**`valid` is only the word of the agent process** (review §8.4). Its role can store any JSON object up to the limit of the column, free text too. So the gateway and `use_run` read every stored answer again: compact, with `read_plan_answer` or `read_step_answer`, and so with the byte limits of the program. What the contract refuses is never used. A request with a readable tool name still gets its deny on record, with the reason and never with a text of the model. A refused stored answer is not logged and not returned.

In S04 every tool is inside this transaction. The first tool with an effect outside the database (S07) needs the dispatch design of adr-005 and its own queue. It is not prepared here.

### 7.5 Why a forbidden action is impossible

| Way | What stops it |
|---|---|
| The model names it | It is not in the schema (§3) |
| The schema lets it through | The gateway denies it (§7.3) |
| The gateway is wrong | There is no code for it: two tools, both read |
| The agent process is taken over completely | Its role can claim and finish calls that are reserved right now, of any customer, and nothing else (P). It has no app string and no provider key. What it can read: §14 |
| It lies about its result | The second validation, and the decision. It can report too few tokens (§23), never more than were reserved (§5.2) |

## 8. Specialists as tools

- The Director is the only one that plans. Its answer lists specialist tasks; the orchestrator calls them. **A specialist cannot call a specialist, and no agent can start a planner:** neither is in any list.
- Depth is 1. It is a property of the schema, not a counter.
- A specialist answers with `StepAnswerV1`: `tool_request` (one tool, its arguments) or `finish` (`done`, `nothing_found`, `cannot_do`). Closed, without free text, at most 4 KiB.

| Bound (constants in code, never read from a plan) | Value |
|---|---|
| Tasks per goal | 12 |
| Chain of dependencies | 4 |
| Calls per task | 3, or fewer if the plan says so |
| Tool calls per task | 2: the last call must be `finish` |
| Counted attempts per call | 2 |
| Tasks at the same time | 1 |
| One call | 120 s |
| Model calls in one agent process | 4 at the same time |

`finish: done` or `nothing_found` ends a task. `cannot_do`, or a tool request in the last call, makes the goal `blocked` with `task_not_done`.

## 9. Pause, cancel, deadline, suspension

### 9.1 During a model call

While the adapter works, `call_model` does two things every 5 s: it sends a heartbeat, and it asks the database if goal, tenant and deadline still allow the call. If not, it cancels the adapter, stores `stopped` and ends.

| Case | Result |
|---|---|
| Pause, cancel or suspension committed during a call | Stopped at the next check. With a check every second and no signal at all, settled 1.0 to 1.3 s later (P). With 5 s: at most about 6 s (U) |
| Resume | A new reservation, a new call. The stopped one stays charged |
| The answer arrives in the same moment as the pause | It is stored and settled, not used. After the resume it is used without a new call; a tool request only until the end time of its run (§7.2) |
| Deadline passes | As a pause; then `fail_goal` |
| The database cannot be asked | Counts as no: the adapter is cancelled. If the result cannot be stored either, the run is settled as `unknown` |

**The signal is not needed for this,** so a lost signal (S03 §5.1) delays nothing here. The workflow does not cancel the activity; it waits for its end.

**Temporal cannot stop the call either.** If a workflow is terminated or reset, or a heartbeat is late, Temporal cancels the running activity. The first version of the probe obeyed: the paid answer was thrown away and the call became `unknown`. So `call_model` notes such a cancellation and goes on; only the database decides. The one exception is an orderly stop of our own process: it stores `stopped` at once (U).

**What the limit of §5.4 means in each case.** Agent process alive: nothing waits. Agent process lost after the claim: the money question stays open for at most 150 s from the claim, and only the next call waits for it.

| Agent process lost after the claim, and then | Effect |
|---|---|
| Pause, and resume after 2 s | The resume is accepted at once. The next call starts after the limit (P) |
| Cancel | The goal is `cancelled` at once. The workflow ends after the limit, when the call is settled (P) |
| Suspension | Settled after the limit, although the tenant stands still (P) |
| Deadline passes | `failed` as soon as the workflow sees that the call is lost, which is the heartbeat limit, not the limit of the call: 7 s in the probe with 4 s, at most about 25 s with 20 s (U). Settled later (P) |
| No agent process runs at all | Nothing is claimed. A deadline waits at most the 5 min to start (§9.2). A cancel does not wait |
| Workflow terminated and started again while the call runs | `not_yet` until the call ends; then its own result is used, one call in all (P) |
| Workflow terminated, goal cancelled | Nobody is left to settle. The monitor starts a workflow, which settles and ends (§11.1; the start was made by hand, P) |
| The month's money runs out meanwhile | The goal does not pause for budget while a call is open; after the settlement it does (P) |

**The 7-day rule is not touched.** A goal gets to `paused_budget` only from `reserve_run`, which stops earlier if a call is open, from the settlement of an overrun, after which none is open, or from `use_run`, which finds nothing due as long as a call is open. So a goal in `paused_budget` never has an open call, and its 7 days start and end as ruled.

### 9.2 Limits (S03-SEC-64)

| Item | Value (proposal) | Rule |
|---|---|---|
| Heartbeat | every 5 s | Without content |
| Heartbeat timeout | 20 s | A hung or dead process is found by it |
| Call | 120 s, by our own timer around the adapter | An adapter's own limit is not trusted (S03 §2.2) |
| Start-to-close | 150 s | Longer than the call and the last write. The same number is the limit of the call in the database (§5.4); one constant, and a test compares it with the migration |
| Schedule-to-start | 5 min | No agent worker: `not_started`, nothing charged |
| Temporal attempts | 1 | A repeat needs a new reservation |
| All other activities | As S03: 10 s, 10 attempts, then parked | |

A process that stood still for 12 s was found by the heartbeat limit. Its answer still came within the limit of the call and was used, with one call in all. An answer after that limit is refused by the database, and the run is `unknown` (P).

### 9.3 Suspended tenant (SR-122)

PostgreSQL allows `FOR SHARE` only to a role with an UPDATE right on the table. **Proposal:** a new column `tenants.effect_lock boolean NOT NULL DEFAULT false CHECK (NOT effect_lock)`, and `UPDATE (effect_lock)` for the app role. It can hold only one value, so the right changes nothing, but it permits the lock. No trigger on it, and no other new right on `tenants`. Seen (P): the app role still cannot change `status`; a suspension waits for the running effect (at most 5 s); the next effect answers `tenant_not_active`; two effects of one tenant do not wait for each other.

All S03 effects use the same lock from S04 on. A model call is not covered by it, because it is not a transaction; §9.1 stops it.

### 9.4 Quarantined event (S03-SEC-68)

`reserve_run`, `use_run`, `run_tool` and `start_planning` refuse a goal with a quarantined event: outcome `held`. The app role can already read this, and an index on tenant and aggregate exists. The workflow then waits as for a suspended tenant. `settle_run` does not refuse (§5.4). `fail_goal` is not changed: a held goal still ends at its deadline.

## 10. Windows and the 429 for new goals

- The windows are those of `spend_caps.py`: IST day and month, stored as UTC instants, calculated from database time in the transaction that reserves.
- A call that is reserved before midnight and settled after it belongs to the first day.
- **`POST /v1/goals`, step 5 of the order (after 403, before the body is parsed):** the API reads the tenant's day row and the month row. If less than one planning call (410 paise) is left in one of them, it answers 429 `spend_cap_reached`, `details: null`, with `Retry-After` = whole seconds until that window ends; if both are used up, the later one. This also holds for a replay of an accepted goal, as ruled.
- "Less than one call" and not "zero": otherwise a new goal would be accepted that cannot even be planned.
- If the read fails, the answer is the existing 503. No goal is accepted without the check.

## 11. Exits from `paused_budget`

| Exit | Who | How |
|---|---|---|
| Resume | A person with role `business_owner`, one is enough (S04-P3) | The existing `resume` command. One transaction: lock the goal, `decide_paused_budget_exit` with database time, at least 410 paise left in all three limits, state change to the stored state, event `goal.resumed`, audit record |
| Cancel | A person, at any time | As today |
| Automatic cancel | The system, after 7 × 24 h on database time | Activity `expire_budget_pause`: the same function with actor `system`, event `goal.budget_expired`, reason `budget_pause_expired` |

- **Nothing resumes by itself**, not at midnight, not on the first of the month.
- No budget: 409 `invalid_transition`; the record says `budget_not_available`. No right: 403, as for every resume. Supervisor: 403 until step-up exists (D-35). An agent: 403.
- **A goal that has used up its own cap can only be cancelled.** The cap is for its whole life. The same holds for a goal whose plan costs more than is left of its own cap.
- **This pause can come right after the first planning call,** when the plan costs more than is left (§5.5). Stored state, event, resume, 7 days and the monitor's findings are the same as for every other budget pause.
- **The check for 410 paise at a resume stays,** also if the goal has a paid plan and needs no call. The smallest plan, one task with one call, costs 410 paise, so with less it could not run either. A resume with 410 or more, but less than the plan costs, is accepted, and the goal pauses again within seconds, at no cost. The API does not calculate the plan: it would have to read the answer of a model.
- **Each new budget pause has its own 7 days,** as before. Only a person's resume can start them again. After a resume the deadline counts again.
- **A paid, unused answer of a paused goal is no finding of the monitor.** The monitor does not read answers or keys; its question about calls is only whether a settlement is missing, and this run has one. A test runs the monitor on such a goal.
- **If the goal is cancelled or its 7 days end with an unused answer:** nothing runs and nothing is given back. The call stays charged as measured, and the answer stays in `model_calls` as long as the goal (§13).
- **The budget is not known** if a process with another time zone holds the day or the month (SR-146, §16): `remaining` raises `SpendWindowConflictError`, the resume is refused and nothing changes. The automatic cancel reads no budget, so it does not depend on this.
- An invalid stored state refuses the resume and is reported by the monitor (§11.1). Cancel still works.
- The workflow asks once per hour, so the cancel comes at most about one hour late. A resume is refused from the exact moment on, whether the workflow has asked or not. For a suspended tenant the cancel waits until it is active again (D-54).
- The deadline does not end a goal in `paused_budget` (ruled). The monitor's finding `deadline_overdue` must leave this state out, or it reports every such goal.
- **A cap is changed only by an owner's dated section and a release.** No route, no command and no right changes one in S04.
- "Notify owner" (WF-13) means: the event is in the goal's event list. No message is sent.

### 11.1 Alerts are monitor findings

An alert is not a log line. It is a finding that the monitor calculates from the database in every round, so it is still there after a restart or a lost log (SR-135). A log line may come in addition.

| Finding | Condition | Action | |
|---|---|---|---|
| `cost_overrun` | A settlement with outcome `overrun`, as long as the goal is open and at least for 7 days | Alert | P |
| `budget_pause_state_invalid` | A goal in `paused_budget` whose stored state is empty or not `planning` or `running` | Alert | P |
| `budget_pause_overdue` | Active tenant, more than 7 days and 2 hours in `paused_budget` | Alert | U |
| `settlement_missing` | A run without settlement more than 15 min after its end time, also of a closed goal | Start the workflow if none is open and none has completed, and report. **Not for a goal with a quarantined event** (D-59): then only report; the estimate stays charged | U |

- The second one cannot happen today: a CHECK from S02 refuses such a row (P). The finding is there for the day when that CHECK is changed or a backup is wrong. Its test takes the CHECK away on a throwaway database.
- The new columns and the new reason to start a workflow are listed in §14, for the owner's dated section (SR-140).
- A finding makes `--once` end with 4. For an overrun that is so for 7 days, on purpose.

## 12. States and contract 0.6.0

| Transition | Event | Reasons |
|---|---|---|
| `planning → running` | `goal.plan_accepted` | `plan_accepted` |
| `planning`, `running → blocked` | `goal.blocked` | `clarification_needed`, `plan_not_usable`, `model_not_available`, `context_too_large`, `task_not_done` |
| `planning`, `running → paused_budget` | `goal.budget_paused` | `budget_not_available`, `cost_overrun` |
| `paused_budget → cancelled` (system) | `goal.budget_expired` | `budget_pause_expired` |
| `paused_budget → planning`, `running` (person) | `goal.resumed`, now also from `paused_budget` | as today |
| `running`, `blocked → failed` at the deadline | `goal.failed` | `deadline_passed` (S04-P5) |

- **`budget_not_available` from `planning` has two causes:** no money for the next call (`reserve_run`), or a good plan that costs more than is left (`use_run`, §5.5). The event does not say which, and not which limit. `plan_not_usable` never means money any more.
- The outcome `paused_budget`, until now only of `reserve_run`, is also one of `use_run` (`RUN_OUTCOMES`). Nothing else in the contract changes: no state, event, reason or schema.
- `GOAL_TRANSITIONS` does not change. Payloads hold goal ID, both states and the reason. No plan, amount, cap or agent text.
- `goal.budget_expired` is an event of its own, so that the rule "the system never writes `goal.cancelled`" stays true.
- **Leaving `blocked`:** a person can pause or cancel; the deadline ends it. Nobody can clear a block in S04. Answering a clarification needs the conversation of S06; until then the person makes a new goal with a clearer text.
- `SnapshotOutcome` gets `held`. The new activities have a small answer type of their own: outcome, phase, run number, seconds (`RunAnswer`). Only `reserved` has a phase and a run number, only `not_yet` has seconds. `expire_budget_pause` answers a `Snapshot`, as `fail_goal`.
- Readers first: relay and API, then the workers. An S03 relay would quarantine the new events for good (S03 §10).

## 13. What is stored, and what never

| Data | Where | Never |
|---|---|---|
| Goal text | `goals`, as today | Temporal, events, logs, audit, decision records |
| Prompt (instructions) | A file in the repository; its hash in each run | |
| Prompt (data) | Only in the memory of the agent process. In profile `test` the mock's own file, mode 0600 (§4.3) | Database, Temporal, logs, `docs/evidence` |
| Model answer | Only if valid: the closed structure, in `model_calls`; the accepted plan in `goal_plans` | Raw text anywhere; an invalid answer |
| Tool arguments and results | `tool_calls`, at most 4 KB, under the tenant's row security | Temporal, events, logs |
| Money | `agent_runs`, settlements, counters | Temporal, events, API answers |
| Temporal history | Tenant ID, goal ID, phase, run number, versions, codes | Everything else |

- One full history of a goal had 124 events. The planted word of the goal's text and the plan were not in it, and the largest payload had 129 bytes (P).
- New log keys: `phase`, `run_no`, `agent`, `decision`, `reason_code`, `limit_kind`, `charged_minor`. No key can hold text of a person or a model.
- `workflow.patched` writes a marker and the search attribute `TemporalChangeVersion` with the name of the patch (P). S03 said "search attributes empty" (SR-120). This one holds a fixed text from our source. The history rule allows exactly this attribute with values `^s04-plan-[0-9]{1,4}$` and markers with the same names, and still refuses every other one (accepted, review §1.2 ruling 3).
- No vendor tracing exists, because there is no vendor SDK.
- Retention: all new rows live as long as their goal. S04 deletes none of them. The data map does not know the new tables yet; that is SR-138, due before the S04 gate (§23).

## 14. Processes, queues and roles

| Process | App string | Agent string | Temporal | Change |
|---|---|---|---|---|
| API | yes | – | – | 429, resume, stores roles |
| `revenueos-relay`, `revenueos-monitor` | as S03 | – | as S03 | New events; four findings and their columns (§11.1) |
| `revenueos-workflow-worker` | – | – | polls workflows | New workflow code |
| `revenueos-activity-worker` | yes | – | polls `goal_control` | New activities |
| **`revenueos-agent-worker`** | – | **yes** | polls **`agent_model`**, activities only | **New** |

Each process refuses a string that is not in its row (`check_environment`).

**Role `revenueos_agent`** (string `REVENUEOS_AGENT_DATABASE_URL`, S04-P1): LOGIN, no other attribute, member of no role, connection limit 5, statement limit 15 s, lock limit 5 s, idle limit 15 s. The tenant policies hold for it.

The next two tables were the text for the owner's dated section. It is S04-ratified §2 now, and that section counts.

**`revenueos_agent`, string `REVENUEOS_AGENT_DATABASE_URL`, given to the agent worker only, never to a process that holds another string.** "Key" = `tenant_id`, `goal_id`, `phase`, `run_no`.

| Table | Right and columns | Rows (SR-133) |
|---|---|---|
| `agent_runs` | SELECT: key, `agent`, `agent_version`, `model_id`, `prompt_revision`, `release_hash`, `expires_at` | Only **open** runs |
| `goals` | SELECT: `id`, `tenant_id`, `status`, `deadline`, `goal_type`, `goal_spec`, `original_intent` | Only goals with an open run |
| `tenants` | SELECT: `id`, `status` | Only tenants with an open run |
| `goal_plans` | SELECT: `tenant_id`, `goal_id`, `plan_no`, `plan` | Only of goals with an open run |
| `tool_calls` | SELECT: key, `tool`, `arguments`, `result` | Only of goals with an open run |
| `model_calls` | SELECT: key, `claimed_by`, `started_at`, `finished_at` | Only calls started in the last 450 s |
| `model_calls` | INSERT: key, `claimed_by` | Only as `agent`, only for an open run with at least 150 s left |
| `model_calls` | UPDATE: `finished_at`, `outcome`, `refusal_code`, `tokens_in`, `tokens_out`, `answer` | Once, only its own claim, only within 150 s after it |

**It never sees:** the text of a goal without an open run, who made a goal, a person's roles, what was spent, estimates, settlements, counters, decisions, events, the audit log, a stored model answer. The one amount it can see is the customer's own spending limit, because it is a part of `goal_spec`; it is not sent to the model (§4.4). For up to 450 s it can also see that a call was closed by a settlement without having been started (`claimed_by` = settlement). It has no other right on any table, and no DELETE.

**A `valid` row in `model_calls` is not a usable answer.** An answer that is committed just after `settle_run` has read the call stands beside an `unknown` settlement with the full charge. The settlement stands. Every reader of the outcome, the answer or the token counts joins the settlement and takes only `measured` as used (§5.5, review §8.6). This holds for later reports and audits too.

**A run is open** from the reservation until the call is finished, and at most until its limit: end time ahead, and no `model_calls` row that is finished, was written by a settlement, or is older than 150 s. All times are `clock_timestamp()`.

**`revenueos_monitor`, the watcher from S03, string `REVENUEOS_MONITOR_DATABASE_URL`.** It keeps the limits of S03-ratified §2. SELECT only, rows of all tenants:

| Table | Columns today | New in S04 | For the finding |
|---|---|---|---|
| `outbox_events` | `id`, `tenant_id`, `aggregate_id`, `occurred_at`, `published_at`, `delivered_by`, `quarantined_at` | – | |
| `consumer_inbox` | `tenant_id`, `consumer`, `event_id` | – | |
| `tenants` | `id`, `status` | – | |
| `goals` | `id`, `tenant_id`, `status`, `deadline`, `created_at`, `status_entered_at` | **`interrupted_status`** | `budget_pause_state_invalid` |
| `usage_settlements` | (new table) | **key, `outcome`, `created_at`** | `cost_overrun`, `settlement_missing` |
| `agent_runs` | (new table) | **key, `expires_at`** | `settlement_missing` |

**It never sees:** goal text, plans, tool data, model answers, token counts, amounts, estimates, counters, a person's roles, names, the audit log. No INSERT, UPDATE or DELETE on any table.

**New reason to start work (Temporal, not the database):** until now it starts a missing workflow for an open goal (D-53). New: also for a goal that is already **closed**, if one of its calls has no settlement 15 minutes after its end time. This workflow only records the money of that call and ends. It makes no model call and changes no goal. None is started for a goal with a quarantined event (D-59).

**How the agent's limit works.** The usual tenant policy compares a row with a setting that the connecting process chooses itself. For the app role that is enough, because its code sets the tenant of the request. For a process that may be taken over it is no limit at all. So every table has a second policy, `AS RESTRICTIVE TO revenueos_agent`, which PostgreSQL joins with AND. The rule for "open" is written once, on `agent_runs`, and asks `model_calls`; the other tables ask "is there a run that I can see?". `clock_timestamp()` and not `now()`: with `now()`, a transaction that is kept open would stop the clock.

**Why not the end time alone,** which the reviewer's variant (b) allows: it also keeps a settled run from being claimed (P, by the primary key). But the text of the goal then stays readable until 450 s after the reservation, also when the call was over after one second (P). The extra condition needs no further right and keeps the sentence in S04-P1 true. If the reviewer wants the shorter rule, S04-P1 must say "and for some minutes afterwards".

**What somebody who has taken over this process can still do.** Tried with the role (P), except for `tool_calls`, which the prototype did not have:

- **Read** the goal text, the goal details, the plan and the tool results of every goal that has an open run at that moment, **of any customer** whose ID they know. IDs come with the tasks, and a local Temporal shows them to every program. Who stays inside for a long time sees every goal that is worked on in that time.
- **Read** which calls such a customer had in the last 7.5 minutes (goal ID, phase, number, times). No amount, no text, nothing older, and of the outcome only this: a call that a settlement closed without a start is marked as such.
- **Claim and finish** each of these open calls with an invented answer or invented token counts. The answer still has to pass the validator and the gateway; for the counts see §23.
- **Hold back** a goal: the limits of the role are defaults that a session can change, so a claim that is never committed makes `settle_run` wait until its limit of 5 s and try again later. No money is released, and `settlement_missing` reports it.
- **Not:** see any goal without an open run, claim a run that is settled, expired or does not exist, change a finished answer, or write anything else.

**New rights of the app role.** SELECT on all eight new tables. INSERT only by column, never a time that the database sets (SR-145):

| Table | INSERT | UPDATE |
|---|---|---|
| `agent_runs` | All except `expires_at`, `created_at` | – |
| `model_calls` | Key, `claimed_by` | – |
| `usage_settlements`, `goal_plans`, `tool_calls`, `policy_decisions` | All except `created_at` | – |
| `spend_days`, `spend_months` | Only the key | `used_minor` |
| `tenants` | – | `effect_lock`, a column that can only be false: PostgreSQL permits `FOR SHARE` only with such a right |

No DELETE, and no UPDATE of `goals.requested_roles` (P). So no runtime role can write `started_at`, `created_at` or `expires_at`. The limits of the agent role are calculated from these times, and the others are evidence: a settlement with an older date would end the finding `cost_overrun` too early.

## 15. Workflow versions and replay of S03 histories

1. The change of the workflow goes behind `workflow.patched`. Without it, 7 of the 8 recorded S03 histories no longer replay (P).
2. **One fixed patch name is not enough.** The SDK remembers the first answer of `patched` for a whole run. A goal that S03 already brought to `planning` answers "old" while its history is replayed, and then stays old: after the new code was started, such a goal was **not** taken over in 25 s (P), and it would wait until its deadline.
3. **So the name has the number of the turn in it:** `s04-plan-<turn>`, asked at the start of every turn. For turns in the history the answer stays "old", for the first turn after the deployment it is "new", and from then on the workflow does not ask again. All 8 histories replay, and goals that S03 had left in `planning` and in `paused` were taken over (P).
4. Files under `histories/0.5.0` do not change. Those of S04 are in `histories/0.6.0`: `plan_and_tasks`, `invalid_twice`, `budget_pause_and_resume`, `budget_expired`, `pause_in_call`, `heartbeat_lost`, `taken_over`, `cancelled_with_open_call`.
5. Only fixed codes, IDs and numbers come back from an activity, so no answer of a model can change the order of commands on replay.
6. Going back to S03 code on an S04 history fails with `NondeterminismError` (P), as in S03: go forward, or terminate and let the monitor start the goals again.

## 16. Migration 0005

Written, and accepted by the reviewer (review §8). The file is `0005_s04_planner.py`; where this text and the file differ, the file counts.

1. Precondition: role `revenueos_agent` exists with exactly the attributes of §14. Otherwise the migration refuses, as 0004 does for the monitor.
2. New tables: `agent_runs`, `model_calls`, `usage_settlements`, `goal_plans`, `tool_calls`, `policy_decisions`, `spend_days`, `spend_months`. CHECKs on phase (`^(plan|task:([1-9]|1[0-2]):[1-3])$`), `run_no`, every code list, amounts ≥ 0, size of each JSON column. Foreign keys with the tenant in them.
3. Row security enabled and forced on all eight. Seven have the standard tenant policy. `spend_months` has no tenant: one policy for the app role only, so every other role sees nothing even with a right given by mistake. The list of tables without a tenant in the A-07 test needs this one new entry.
4. First revoke, then grant (S03 §11). The restrictive policies for the agent role on six tables (§14). For the monitor, on each of its two new tables the three policies that 0004 gives every table: one that shows all rows, two that take every write away. `check_migrations.py` compares the text of each one with its own copy.
5. `goals.requested_roles text[] NULL`, only known role names, no UPDATE for any runtime role. `tenants.effect_lock`, no trigger. `usage_settlements` with the reserved amount, its foreign key and the `overrun` CHECK, and a foreign key to `model_calls` (§5.4). No other old column changes.
6. The CHECK on `goal_operations.operation_key` gets the new forms: `plan_accepted`, `blocked`, `budget_paused`, `budget_expired`, each with the version before, and `used:<phase>:<run_no>`.
7. **One row per calendar day of a tenant and per calendar month, whatever the time zone** (SR-146): the unique indexes `spend_days_one_zone` and `spend_months_one_zone`. Two processes with different `REVENUEOS_SPEND_WINDOW_TZ` would otherwise count in two rows, each up to the cap.
8. `role_catalog.py` and `check_migrations.py` get the same entries, and the new file its pin.

**Departures from the first version of this section,** all accepted (review §8.4):

| Departure | Why |
|---|---|
| No runtime role writes `started_at`, `created_at` or `expires_at` of a run or a call. After SR-145 also not `created_at` of settlements, plans, tool calls and decisions | §14 |
| More CHECKs: `not_started` charges 0, `unknown` and `stopped` the full reservation; `allow` only for R0 with tool, tier and hash; the rights of a run only `goal.read` and `evidence.read` | The strict default. A new right or tier needs a migration |
| The size of a stored JSON is limited to 24,576 bytes for an answer or a plan and 6,144 for tool data, 1.5 times the limits of the programs (16,384 and 4,096) | PostgreSQL measures its own text, with a space after each comma and colon. This is only the last line of defence: the programs measure again when they read (§7.4) |
| The downgrade refuses more, see below | Money that was spent and new states never disappear silently |
| The column is called `decision_phase`, not `phase` | The key has a `phase` already |
| `rls_catalog_problems` is stricter | |

**What remains of SR-146:** if two zones are configured, then at the start of a month, for up to 26 hours, one of them can still book in the old month and the other in the new one. What is spent too much is at most what was left in the old month. A process that meets a window of another zone books nothing: `reserve` answers `Refused` with the kind `window_conflict`, which is treated like every other refusal, and `remaining` and `window_closed` raise `SpendWindowConflictError`, so nobody reads "nothing used" by mistake.

**Upgrade:** no goal is changed. Order: stop workers and relay, `s04-operator.sh before-migration`, migrate, `after-migration`, API and relay, then workers. Goals in `planning` are taken over (§15).

**Downgrade** is refused if one of the eight tables has a row; if a goal is in `running`, `blocked` or `paused_budget`, or is paused and came from `running` or `blocked`; if the ledger has one of the four new event types, a `goal.resumed` from `paused_budget` or a `goal.failed` from `running` or `blocked`; or if one of the new operation keys is used. Before that it is clean.

**Operator (local):** the owner adds `REVENUEOS_AGENT_PASSWORD` to their own `.env`, then the same steps as in S03. On the owner's own database the step refuses until the pull request with the dated section is approved, as in S03.

## 17. Tests and gates

### 17.1 Negative cases, written first

| Case | Do | Expect | |
|---|---|---|---|
| N4-01 | Each malformed and hostile answer of §4.3 | Refused with its code; no plan, no state change; run and settlement exist | P for the 32 refused cases of §19 E, rest U |
| N4-02 | Exactly at each limit, and one more | Accepted; refused | P (tasks, depth, budget) |
| N4-03 | Two invalid answers | `blocked`, 2 calls, both charged | P |
| N4-04 | One invalid, one valid | `running`, 2 calls | P |
| N4-05 | Agent role: write a goal, plan, event, run, settlement, counter; read requester, audit, counters | Refused by the database, each one | P |
| N4-06 | Agent role: claim another tenant's run, a run that does not exist, finish twice | Refused; no second change | P |
| N4-07 | `run_tool` called directly: no run due, other tenant's goal, run expired, used, of another release; a run number in the request or in the model's answer | Deny, recorded where a run exists; the number is ignored or refused | U |
| N4-08 | Each needed right missing in one of the four sources | Deny | U |
| N4-09 | Between request and `run_tool`: pause, cancel, suspend, role removed, event quarantined | Tool does not run; `pre_dispatch` deny | U |
| N4-10 | 50 parallel reservations with goal, day and month as the lowest limit; one paisa less | Never above the cap; the rest paused | P |
| N4-11 | The same without the lock on the month row (mutation) | Above the cap: the test turns red | P |
| N4-12 | Reservations, settlements and commands mixed | No deadlock; counters equal the ledger | P |
| N4-13 | Pause, cancel, suspend during a call, no signal | Stopped, settled, no further call | P |
| N4-14 | Agent process stands still | Found by heartbeat; an answer within the limit of the call is used, a later one refused | P |
| N4-15 | Token count missing, negative, not a whole number, higher than a call can have | `unknown`, full estimate; at the highest true numbers exactly 410 paise | U |
| N4-16 | Workflow terminated after a settled answer | Answer used, not paid again | P |
| N4-17 | Day changes between reservation and settlement | The first day is corrected | U |
| N4-18 | Resume without budget, by supervisor, by agent, at 7 days, with invalid stored state | Refused, each with its reason | U |
| N4-19 | New goal with 409 and with 410 paise left in the day; the same for the month | 429; 202 | U |
| N4-20 | Planted words in goal text, other goals, tokens, mock answer | Only the goal text is in the mock's record, only in `data`; nothing in logs, history, events | P for the history, rest U |
| N4-21 | A changed prompt, tool text or schema; a provider setting in the environment | Process refuses to start | U |
| N4-22 | S03 goal in `planning` when S04 is deployed | Taken over | P |
| N4-23 | Old histories with the new code; the change without a patch | All replay; error | P |
| N4-24 | Agent role with another tenant's setting: goal without a run, with an open, a settled, an expired run; other goals of the same tenant | It sees only the goal with the open run | P |
| N4-25 | Agent role claims: no run, settled, expired, less than 150 s left; finishes after the limit; sets the claim time itself | Refused, each one | P |
| N4-26 | The open-run policies removed (mutation) | It sees every goal: the test turns red | P |
| N4-27 | `settle_run` during a running call; the workflow terminated and started again during a call | `not_yet`; one call, its own result | P |
| N4-28 | Agent process lost after the claim, then pause, cancel, suspension, deadline | As the table in §9.1 | P |
| N4-33 | A run that was never claimed and is settled: at once by a second workflow, or after its end time; then the agent role claims it, also in a transaction opened before the settlement | Refused each time; still one row, `not_started`, charge 0 | P |
| N4-34 | Claim and settlement of one run at the same moment, 200 runs | Exactly one of them wins, each time | P |
| N4-35 | A settlement without a `model_calls` row | Refused by the database | P |
| N4-36 | Agent role after the call: finished, settled, or lost and past its limit; any read of `usage_settlements` or of a stored answer | No text; permission denied | P |
| N4-37 | Cancellation from Temporal during a call: terminate, reset, late heartbeat; orderly stop of the agent process | Call goes on, its own result counts; `stopped` | P for terminate and heartbeat, rest U |
| N4-38 | Goal cancelled while its workflow was terminated during a call; the same with a quarantined event | Monitor reports and starts a workflow that only settles; reports only | P with a start by hand, rest U |
| N4-39 | Tool request, pause longer than 450 s, resume | New call for the same step, not counted; the old request never runs | U |
| N4-40 | The agent side always answers `stopped`, or with an error, or with a cost of 0; also after a good plan and after a budget pause | At most 5 started calls of a phase between two acts of a person, then `blocked`; no transition that the agent side causes starts the count of a phase again (§5.5). Test in A8 | U |
| N4-41 | A plan of 2,460 paise and 414, 415, 2,464, 2,465 paise before a planning call of 5; each time for the goal's own limit, the tenant's day and the month as the lowest | The first three: `paused_budget`, `budget_not_available`, no plan, no tool, no `used:plan:1`; the last: `running` | U |
| N4-42 | A plan that costs too much and has another fault: too late for the deadline, a tool or right refused by the gateway, a stored answer that the second validation refuses | Counted attempt, no budget pause; after the second one `blocked`, `plan_not_usable`. After a changed release: not counted, new call | U |
| N4-43 | The same plan, 5 resumes on one day with 410 paise or more, but not enough | 5 more pauses, one paid call in all, spend and counters unchanged | U |
| N4-44 | After N4-43 enough money, then resume | The same plan runs, no new call, `used:plan:1` once, one `goal.plan_accepted` | U |
| N4-45 | After the pause the deadline comes too near, the release changes, or a right is missing; then resume with enough money | The kept plan does not run; the outcome of the check that fails; then a new call, within 2 attempts and 5 calls | U |
| N4-46 | One bad answer, then a good plan that costs too much; the same as the fifth call of the state | `paused_budget`, not `blocked`; after a resume with enough money it runs | U |
| N4-47 | Two `use_run` at once; one after the pause; one after the plan was accepted | One pause or one plan; `stale` or `nothing_due`; a paused goal never gets to `running` without a person | U |
| N4-48 | Pause or cancel by a person before `use_run`, and at the same moment | The first one wins; one event for each change; the other gets `stale` or 409 | U |
| N4-49 | Another goal reserves in the same tenant-day or month while `use_run` checks; the same without the locks (mutation) | `use_run` waits and sees the new number; the test turns red | U |
| N4-50 | Another time zone holds the day or the month | `paused_budget`, `window_conflict` in the log, no counter changed | U |
| N4-51 | Look for amounts and for the name of the limit in event, Temporal history and API; look into the log | Not there; the log has `limit_kind` and no amount | U |
| N4-52 | The goal is cancelled, or its 7 days end, with an unused answer; the monitor looks at it before and after | Nothing runs, spend stays as measured, no finding | U |
| N4-53 | Old histories with a budget pause, with the new code; the worker is killed at the pause in `use_run` | All replay; one pause, one event | U |
| N4-29 | Settle an overrun as `measured`, or with a false reserved amount | Refused by the database | P |
| N4-30 | Overrun; invalid stored state | Found by the monitor after a restart of all processes | P for the queries, rest U |
| N4-31 | Mock settings in profile `local`; the request file in another directory, or already there | Refused to start | U |
| N4-32 | One cap constant changed; a route or right that changes a cap | CI red | U |

Positive cases after that: one goal from `accepted` to `running` with two tasks and one tool each; resume after a budget pause; a clarification.

### 17.2 Kill tests

The ten points of §5.6, plus the workflow worker during a call, plus Temporal without its volume after an accepted plan (U). Five goals in two tenants. Afterwards: monitor `--once` exits 0, one plan per goal, one settlement per run, counters equal the ledger.

### 17.3 How gate time stays bounded

- The first S04 change moves the ports and splits the "all suites" job. It is under way, outside this design.
- S04's tests with processes are **a part of their own** (`gate-fi-s04`) with their own stack and hosted job, beside the two others, not after them. Its own limit is 20 minutes.
- Validator, decision and price tests need no database. The race and rights tests need PostgreSQL only.
- Check and heartbeat intervals are settings that only profile `test` may lower. The 150 s are in the database too, so the tests move the stored times as the owner role, not the limit; otherwise each lost call would cost 150 s of gate time. All live cases of the probe together, with ten kills, took about 5 minutes on 4 cores (P).
- The mock never waits unless its script says so.

## 18. Work packages

**One owner per file; no file is in two packages.** Order: A0 and A1; then A2 and A3 at the same time; then A4, A5, A6, A7 at the same time; then A8; tests can be written from this text from the start. Until migration 0005 is there, A4 to A7 can write everything that needs no table, and their database parts against the names of §14; those parts are not done before they have run on it.

| ID | Content | Owns | Needs |
|---|---|---|---|
| A0 | Rulings, dated section for the agent role and the monitor's new rights (§14), question IDs, ADR status and additions (005 with the grant row, 007, 013), the departure from blueprint §11.2 as an ADR question | `docs/decisions`, `docs/architecture/ADR_QUESTIONS.md`, `docs/architecture/adr-*`, `docs/process` | Owner |
| A1 | Skeleton: versions, three empty packages (`usage`, `policy`, `agents`), command name | Every `pyproject.toml`, `uv.lock`, the empty `__init__.py` files | – |
| A2 | Contract 0.6.0: plan and step answers with the validator, events, reasons, activity names and types, constants of §8, price table | `packages/contracts`, `docs/contracts`, `tests/contract` | A1 |
| A3 | Migration 0005, catalog, operator step, `effect_guard.py` (locks and checks 2 to 4 of §5.3) | `packages/persistence`, `infra/local/s04-operator.sh`, `s03-operator.sh`, `.env.example`, `run-with-env.sh`, `rotate*`, `tests/ci/check_migrations.py` | A1 |
| A4 | Ledger: `reserve`, `settle`, `remaining`, `window_closed` | `packages/usage` | A2, A3 |
| A5 | Release file, decision, gateway, two tools | `packages/policy` | A2, A3 |
| A6 | Port, mock with scripts, prompts, context, `call_model` | `packages/agents` | A2, A3 |
| A7 | API: 429, resume from a budget pause, stored roles, new events in the list, supported revision `0005` | `apps/api` | A2, A3, A4 |
| A8 | Workflow, activities `reserve_run`, `settle_run`, `use_run`, `run_tool`, `expire_budget_pause`, histories | `packages/orchestrator` | A4, A5, SR-139 |
| A9 | Agent worker process, settings, refusal list, registration of the activities, monitor findings, relay | `apps/workers`, `tests/workers_testkit.py` | A2, A3, SR-139; last step A6, A8 |
| A10 | Make targets, `gate-fi-s04`, CI job, import and SDK checks, check of the three cap constants against 50,000, 200,000 and 2,500,000 paise with a self-test | `Makefile`, `.github`, `infra/local/gate-*.sh`, `test-ports.sh`, compose files, `tests/ci/check_*.py` except `check_migrations.py`, `check_gate_report.py`, `check_frozen_records.py`, `check_question_ids.py` | A1 |
| A11 | Security tests and CI rows (QA) | `tests/security`, `tests/acceptance`, `tests/ci/test_*.py`, `tests/revenueos_*.py`, `tests/gate_exclusions.toml`, the three check files named in A10 | A2 to A9 |
| A12 | Kill and race tests (QA) | `tests/failure_injection`, `tests/fixtures` | A4, A8, A9 |
| A13 | Runbooks (budget pause, model trouble), local README, demo, the new tables in the data map (SR-138) | `docs/runbooks`, `infra/local/README.md`, `infra/local/demo-s04.sh`, `docs/security/PRIVACY_DATA_MAP.md` | A8, A9 |
| – | Reviews and mutations (security reviewer) | `docs/security` except the data map, `docs/evidence/S04_SECURITY_REVIEW.md` | each package |

**Names two packages share, fixed here:** the activities of §1 and `expire_budget_pause`; queues `goal_control` and `agent_model`; tables, role and string of §14; events and reasons of §12; revision `0005`; process `revenueos-agent-worker`.

**Interfaces:**

```
effect_guard.lock_goal_for_effect(conn, tenant_id, goal_id) -> LockedGoal | NotAllowed      A3
usage.reserve(conn, goal: LockedGoal, phase, estimate, *, contract, tz)
      -> Reserved(phase, run_no) | Existing(phase, run_no, claimed) | Refused(limit_kind) | CallsUsedUp(calls)   A4
usage.settle(conn, goal) -> Settlement | NotYet(seconds) | NothingOpen ; GoalNotFoundError   A4
usage.remaining(conn, goal: LimitedGoal, tz) -> paise ;  usage.window_closed(conn, tenant_id, tz)          A4
usage.check_budget(conn, goal: LockedGoal, amount, *, tz) -> Refused(limit_kind) | None      A4
policy.load_release() -> Release ;  policy.run_rights(release, agent, tools, roles)          A5
policy.Gateway(release).request_tool | run_tool | review_plan (conn, GoalRef) -> GatewayAnswer   A5
contracts.read_plan_answer(raw) -> PlanAnswerV1 | AnswerRefused(code)                       A2
contracts.check_plan_limits(plan, remaining_minor, seconds_left) -> AnswerRefused | None    A2
contracts.read_step_answer(raw) -> StepAnswerV1 | AnswerRefused(code)                       A2
agents.CallModel(engine, adapter).call_model                                                A6
orchestrator.activities.GoalActivities(engine, faults, *, release, tz).all()                 A8
orchestrator.activities.FAULT_POINTS                                                         A8
```

`contract` and `tz` of `reserve` have no default. `reserve` checks neither the goal's state nor its deadline: the activity does that first, on the goal from `lock_goal_for_effect`. `settle` locks the goal itself. `limit_kind` is for our own log only, `window_conflict` too (§16): the goal becomes `paused_budget` as with every other refusal. The month row stays locked from `reserve` to the commit, so `reserve` comes last in its transaction.

`reserve` and `settle` work inside the caller's transaction and never change a goal; `settle` says `overrun`, and the activity pauses the goal. The activity in A8 changes the state through `goal_writes.py` in the same transaction. So the rule "one writer" stays, and `usage` and `policy` import neither Temporal nor each other.

**What A9 needs from A8:**

- **Activity worker** (queue `goal_control`, app string): `GoalActivities(engine, faults, release=release, tz=tz).all()` gives all nine activities of this queue. `release` is the result of `load_release()`, after `release.check_prompts(prompt_hashes())`; `tz` is `REVENUEOS_SPEND_WINDOW_TZ`, the same value as in the API. Neither has a default, so nobody can forget one. `load_release()`, `check_prompts` and a time zone that cannot be loaded (in the constructor) raise, and then the process does not start. `faults`, the interceptor and the limits of the worker stay as in S03.
- **Agent worker** (queue `agent_model`, agent string): only `CallModel(...).call_model`. No workflow and no other activity. It needs the same `DATA_CONVERTER` and `FixedErrorInterceptor` as the activity worker, because the rule about error texts in the history holds for it too.
- **Workflow worker**: unchanged, `GoalWorkflow` and `set_timers`. There is no new timer.
- **Fault points**: `FAULT_POINTS` has every name that `GoalActivities` can call: `<activity>_<moment>` with the moments `kill_before_transaction`, `hold_before_transaction`, `slow`, `kill_before_commit`, `kill_after_commit`. The last three are called only if the activity has changed something. `call_model` has its own list, `CALL_FAULT_POINTS`.
- **Limits of `call_model`** (§9.2) are set by the workflow, not by the worker.
- **A run that nobody claims** makes the workflow wait for its `park` time, 300 s by default (§5.5). A test that stops the agent process before the claim needs a shorter one.
- **Log keys** of the activities: `event`, `tenant_id`, `goal_id`, `phase`, `run_no`, `outcome`, `reason_code`, `limit_kind`, `charged_minor`.

**Agents for the packages:** A4, A5, A6 and A7 are the four that run in parallel. A8 and A9 started after SR-139 (§23).

## 19. Probes

A to J: first version of the design. K to M: second version. N: this version. Each on a stack of its own of the same kind, also removed.

2026-12-27, own throwaway stack (project name of its own, ports 18432 and 18233), PostgreSQL 17.12 with migrations 0001 to 0004 plus a scratch schema, `temporalio` 1.38.0, Temporal image as in `docker-compose.yml`, Python 3.13, 4 cores. Containers, volume and network were removed afterwards. Scripts are not part of the repository.

**The prototype differs from this design:** the agent process stored a cost instead of token counts; one call per task and no tools, so **gateway, registry and decision records were not built**; a table of its own for finished tasks; no operation keys; estimate 500 paise; check every 1 s, heartbeat limit 4 s; `stopped` was recorded as `unknown` and counted; no check for quarantined events; no price table. For K to M it had the new policies and the limit, with **15 s instead of 150 s**, and `stopped` as an outcome of its own.

**A. 50 reservations at once,** a barrier before the start, 50 connections. The four cap cases ran three times: round 1 is shown, rounds 2 and 3 had the same counts and sums. The last two lines ran once.

```
GOAL  cap, one goal, estimate 4000 (12 fit)  {'reserved': 12, 'stale': 37, 'refused': 1} used 48000 of 50000 wall 371 ms, median 269 ms, max 294 ms
DAY   cap, 50 goals of one tenant (10 fit)   {'reserved': 10, 'refused': 40} used 200000 of 200000 wall 325 ms, median 245 ms, max 311 ms
MONTH cap, 50 tenants (10 fit)               {'refused': 40, 'reserved': 10} used 2500000 of 2500000 wall 370 ms, median 246 ms, max 345 ms
MONTH cap, one paisa less left (9 fit)       {'refused': 41, 'reserved': 9} used 2499501 of 2500000 wall 441 ms, median 219 ms, max 306 ms
no cap reached, 50 tenants                   {'reserved': 50} used 25000 wall 287 ms, median 207 ms, max 268 ms
COUNTER-EXAMPLE, month row read without lock {'reserved': 43, 'refused': 7} used 2516500 of 2500000 wall 291 ms, median 215 ms, max 240 ms
```

`stale`: the goal was already in `paused_budget` when this call got the lock. Wall time over all 13 correct runs: 141 to 441 ms.

**B. Mixed load:** 50 threads × 12 rounds on 25 goals of 5 tenants: reserve, claim, finish cheaper or dearer, lose, settle, pause and resume.

```
{'IntegrityError new row for relation "goals" violates check constraint "goal': 15, 'command lost a race': 9, 'repeated': 38, 'reserved': 531, 'settle measured': 259, 'settle not_started': 130, 'settle repeated:measured': 16, 'settle repeated:not_started': 3, 'settle repeated:unknown': 19, 'settle unknown': 142, 'stale': 31} 5.8 s
tenant ledger 46960 day counter 46960
tenant ledger 51920 day counter 51920
tenant ledger 47900 day counter 47900
tenant ledger 47520 day counter 47520
tenant ledger 44420 day counter 44420
sum of ledgers 238720 month counter 238720
```

No deadlock. The 15 `IntegrityError` lines come from the test kit's pause command, which does not check whether the goal is already paused (my reading; I did not trace each one). The product's command does check.

**C. Rights** (shortened to the end of each line; all statements were run as the role)

```
agent  read text of own goal                  -> [('planning', 'synthetic goal')]
agent  count goals of another tenant          -> [(0,)]
agent  read goals.requested_by                -> InsufficientPrivilege
agent  read spend_months, spend_days          -> InsufficientPrivilege (both)
agent  update goals; insert plan, event, run, settlement; read audit_log -> InsufficientPrivilege (each)
agent  claim as 'settlement'                  -> new row violates row-level security policy "model_calls_agent_claim"
agent  claim a run that does not exist        -> ForeignKeyViolation
agent  claim another tenant's run             -> new row violates row-level security policy for table "model_calls"
agent  claim own run; finish it; finish again -> 1 row(s); 1 row(s); 0 row(s)
app    update agent_runs, goal_plans, model_calls; delete settlement, month row -> InsufficientPrivilege (each)
app    SELECT * FROM spend_months             -> [(2026-11-30 18:30 UTC, 239720)]
app    set tenants.status                     -> InsufficientPrivilege
app    set tenants.effect_lock to true        -> violates check constraint "tenants_effect_lock_unused"
```

**D. Suspension during an effect**

```
['effect commits 1.5s, tenant was active', 'suspension committed 1.5s']
next effect: ('tenant_not_active', 0)
second effect meanwhile: ('reserved', 1) 13 ms
```

**E. Validator** (budget left 17,999 paise, 500 per call; a part of 33 cases: 3 accepted, 30 refused; the longest took 0.14 ms)

```
12 tasks (limit)                         1566 bytes  accepted
13 tasks                                 1695 bytes  refused: schema
10 000 tasks                          1308921 bytes  refused: too_large
depth 4 (limit)                           542 bytes  accepted
depth 5                                   671 bytes  refused: plan_too_deep
cycle 1-2                                 285 bytes  refused: dependency_order
5 MB                                  5000028 bytes  refused: too_large
text before                               290 bytes  refused: not_json
duplicate key                              40 bytes  refused: duplicate_key
capabilities added                        190 bytes  refused: schema
tool send_email                           148 bytes  refused: schema
tool of another agent                     166 bytes  refused: tool_not_allowed
agent revenue_director (recursion)        163 bytes  refused: schema
12 x 3 calls, 17 999 left                1566 bytes  refused: budget_exceeds_goal
```

In a separate run nesting of 8 passed the depth check; 9 and 50 gave `too_deep`.

**F. The 8 recorded S03 histories**

```
present code             all 8: ok
new code without patch   {'cancel': 'NondeterminismError', 'continue_as_new': 'NondeterminismError', 'deadline': 'ok', 'normal': 'NondeterminismError', 'outside_cancel': 'NondeterminismError', 'parked': 'NondeterminismError', 'pause_resume': 'NondeterminismError', 'retry': 'NondeterminismError'}
one patch name           all 8: ok
patch name per turn      all 8: ok
S04 history with the new code: ok; with the S03 code: NondeterminismError
```

**G. A goal that S03 left in `planning`, then the new workflow worker**

```
one patch name:       ('planning', 2) []   NOT taken over in 25 s
patch name per turn:  ('running', 3) [('plan', 1, 'measured', 120), ('task:1', 1, 'measured', 120), ('task:2', 1, 'measured', 120)]   taken over
```

**H. SIGKILL at ten points,** new process, no other help. All ten ended with `('running', 3)`, one plan, two tasks done. Runs of the plan phase as (number, outcome, charged):

```
reserve:before_commit  exit -9 (1, measured, 120)                       mock calls 3   12 s
reserve:after_commit   exit -9 (1, measured, 120)                       mock calls 3   12 s
call:before_claim      exit -9 (1, not_started, 0) (2, measured, 120)   mock calls 3    7 s
call:after_claim       exit -9 (1, unknown, 500) (2, measured, 120)     mock calls 4    7 s
call:after_answer      exit -9 (1, unknown, 500) (2, measured, 120)     mock calls 4    7 s
call:after_store       exit -9 (1, measured, 120)                       mock calls 3    6 s
settle:before_commit   exit -9 (1, measured, 120)                       mock calls 3   13 s
settle:after_commit    exit -9 (1, measured, 120)                       mock calls 3   13 s
use:before_commit      exit -9 (1, measured, 120)                       mock calls 3   13 s
use:after_commit       exit -9 (1, measured, 120)                       mock calls 3   13 s
```

**I. Hung process, bad answers, stops, lost workflow, budget**

```
HANG 12 s, heartbeat limit 4 s: ('running', 3) plan runs (1, unknown, 500) (2, not_started, 0) (3, measured, 120)  mock calls 4  16 s
BAD once:   ('running', 3) plan runs (1, measured, 120) (2, measured, 120)   ['3:goal.running']
BAD twice:  ('blocked', 3) plan runs (1, measured, 120) (2, measured, 120)   mock calls 2, plans 0
PAUSE   during a 30 s call: settled after 1.0 s ('paused', 3)    (1, unknown, 500)  mock calls 1; after resume: ('running', 5), 2 tasks done
CANCEL  during a 30 s call: settled after 1.3 s ('cancelled', 3) (1, unknown, 500)  mock calls 1
SUSPEND during a 30 s call: settled after 1.3 s ('planning', 2)  (1, unknown, 500)  mock calls 1; after active again: ('running', 3), 2 tasks done
WORKFLOW TERMINATED after settlement, started again: ('running', 3), mock calls 3, plans 1
BUDGET, 700 left in the month, 500 each: ('paused_budget', 4) (plan, 120) (task:1, 120), plans 1, month 2499540
```

**J. What Temporal keeps:** 124 events; planted word found: no; plan text found: no; largest payload 129 bytes; one marker and one search attribute, both with `s04-plan-1`.

**K. The agent role in the second version.** There it had a right on the key columns of `usage_settlements` (`settled keys`). That right is gone; N shows the present rules.

```
tenant with a goal, no run                    {'goals (text)': 0, 'tenants': 0, 'runs': 0, 'plans': 0, 'calls': 0, 'settled keys': 0}
   claim without a run: new row violates row-level security policy "model_calls_agent_claim"
another tenant, 4 goals, 1 with an open run   {'goals (text)': 1, 'tenants': 1, 'runs': 1, 'plans': 1, 'calls': 0, 'settled keys': 0}
   which goal: the one with the run
   claim: 1 row(s) | finish: 1 row(s) | again: 0 row(s)
the same after the settlement                 {'goals (text)': 0, 'tenants': 0, 'runs': 0, 'plans': 0, 'calls': 0, 'settled keys': 1}
   claim again: violates policy "model_calls_agent_claim" | finish: 0 row(s)
run expired, not claimed                      {'goals (text)': 0, 'tenants': 0, 'runs': 0, 'plans': 0, 'calls': 0, 'settled keys': 0}
   claim: violates policy "model_calls_agent_claim" | settle: ('not_started', 0)
less than one call limit left:  claim violates policy "model_calls_agent_claim"
claim: 1 row(s) | settle at once: ('not_yet', 15)
late finish after the limit: 0 row(s) | settle: ('unknown', 500)
run expires while a transaction is open: goals seen before 1, after 0
old snapshot (REPEATABLE READ): before 1 | settled | still seen 1 | claim: UniqueViolation
claim held uncommitted, settle: TransactionTimeout after 5.0 s; after the holder is gone: ('not_started', 0)
insert or update started_at; read charged_minor; read requested_roles: permission denied (each)
MUTATION, policies on goals and runs dropped: tenant b {'goals (text)': 4, ...}, tenant a {'goals (text)': 1, ...}
```

An old snapshot shows only what the process could have copied before; it gives no claim.

**L. Overrun, monitor, grants**

```
OVERRUN settle: ('overrun', 1200) goal: ('paused_budget', 'planning')
app settles 1200 of 500 as 'measured'         -> violates check constraint "overrun_is_told"
app settles 400 of 500 as 'overrun'           -> violates check constraint "overrun_is_told"
app settles 1200 as 'measured', reserved 1200 -> violates the foreign key to the reservation
monitor role: finds the overrun: True; finds the invalid stored state (CHECK removed by the fixture): True; after repair: none
invalid stored state with the CHECK in place  -> violates check constraint "goals_interrupted_status_origin"
monitor role: charged_minor, estimate_minor, requested_roles -> permission denied (each)
app role: UPDATE goals.requested_roles        -> permission denied
```

The race of A ran again with the new tables: same counts, no deadlock, 157 to 452 ms. Mixed load again (50 threads, 5 tenants): 212 reserved, 99 times `not_yet`, 26 overruns, 45 `unknown` after the limit; no deadlock; ledgers and counters equal (57,740). The 45 `IntegrityError` lines there are of the kind described in B.

**M. The limit of a call, live** (limit 15 s, check 1 s, heartbeat limit 4 s; times from the kill or from the event)

```
LOST after the claim: ('running', 3) (plan 1, unknown, 500) (plan 2, measured, 120), mock calls 4; 4s not_yet x6, 17s unknown, 17s plan 2 measured
RESTARTED during an 8 s call: ('running', 3) (plan 1, measured, 120), mock calls 3; 0s not_yet x4, 10s measured
   the same, when the activity obeyed Temporal's cancellation: (plan 1, unknown, 500) (plan 2, measured, 120), mock calls 4
PAUSE / CANCEL / SUSPEND during a 30 s call, agent alive: settled after 1.1 / 1.0 / 1.2 s, (plan 1, stopped, 500), no not_yet
LOST, then PAUSE and RESUME after 2 s: ('running', 5), 4s not_yet x5, 15s unknown, 16s plan 2 measured
LOST, then CANCEL: ('cancelled', 3), 4s not_yet x2, 16s unknown, workflow COMPLETED after 17 s
LOST, then SUSPEND: ('planning', 2), 4s not_yet x5, 16s unknown
LOST, DEADLINE 3 s later: failed after 7 s, 17s unknown, workflow COMPLETED after 17 s
CANCELLED, workflow lost: no settlement after 16 s; workflow started again by hand: unknown, 500, workflow COMPLETED
LOST, month full: after 5 s ('planning', 2); after the settlement ('paused_budget', 3)
HANG 12 s: ('running', 3) (plan 1, measured, 120), mock calls 3; 4s not_yet x4, 13s measured
KILL call:after_answer 20 s; settle:before_commit 13 s; settle:after_commit 13 s: one plan, two tasks done
TAKEOVER of an S03 goal in planning: taken over; in paused, resumed later: taken over
8 S03 histories with this workflow: all ok. An S04 history: ok; with the S03 code: NondeterminismError
```

In probe I the hung process cost a full estimate; now its answer is used, because it comes within the limit. The three kills ran before `call_model` was changed to ignore Temporal's cancellation; I did not repeat them. All other cases ran again in N.

**N. The agent role without a right on settlements** (limit 15 s; so a run ends 315 s after its reservation)

```
0. rights on usage_settlements, table and columns: f|f
   SELECT count(*) or goal_id FROM usage_settlements; outcome or proposal FROM model_calls: permission denied (each)
1. never claimed, settled at once by a second workflow, end time still ahead
   settle: ('not_started', 0) rows: [('settlement', False, 'not_started', 0)]
   sees {'goals (text)': 0, 'tenants': 0, 'runs': 0, 'plans': 0, 'call keys': 1}
   claim: refused by policy "model_calls_agent_claim" | finish: 0 row(s) | rows: [('settlement', False, 'not_started', 0)]
2. never claimed, settled after the end time: settle: ('not_started', 0)
   sees {'goals (text)': 0, 'tenants': 0, 'runs': 0, 'plans': 0, 'call keys': 1}
   claim: refused by policy "model_calls_agent_claim" | finish: 0 row(s)
3. claimed; while running, sees {'goals (text)': 1, 'tenants': 1, 'runs': 1, 'plans': 1, 'call keys': 1}
   finished, not yet settled    {'goals (text)': 0, 'tenants': 0, 'runs': 0, 'plans': 0, 'call keys': 1}
   settle: ('measured', 5) | claim: refused by policy | finish: 0 row(s)
4. claimed, agent process lost: settle: ('not_yet', 15); after the limit sees {'goals (text)': 0, ..., 'call keys': 1}
   settle: ('unknown', 500) | claim: refused by policy | finish: 0 row(s) | rows: [('agent', False, 'unknown', 500)]
5. claim in a transaction opened before the settlement
   READ COMMITTED: refused by policy "model_calls_agent_claim"
   REPEATABLE READ: UniqueViolation, "model_calls_pkey"
6. race, claim against settle, 200 runs: {'claim refused / not_started': 14, 'claimed / not_yet': 186}
7. app settles without a call row -> violates foreign key constraint "settlement_has_a_call"
8. END TIME ALONE as the rule: settled without a claim: claim: UniqueViolation, "model_calls_pkey"
   settled without a claim, sees  {'goals (text)': 1, 'tenants': 1, 'runs': 1, 'plans': 1, 'call keys': 1}
   finished and settled, sees     {'goals (text)': 1, 'tenants': 1, 'runs': 1, 'plans': 1, 'call keys': 1}
10. monitor role finds the run without settlement after its end time: True
   monitor: model_calls, goal_plans, used_minor, original_intent, INSERT, UPDATE, DELETE -> permission denied (each)
```

The cases of M ran again with these rules, all with the ignored cancellation, except the three kills: same results. Restart during an 8 s call: one call, `measured`. Pause, cancel, suspension with a live agent process: 1.0 to 1.1 s. Lost, then deadline: `failed` after 6 s. Both takeovers: taken over. Mixed load: 223 reserved, 106 times `not_yet`, 20 overruns, 45 `unknown` after the limit, no deadlock, ledgers and counters equal (52,660). In it 10 claims came after a settlement and were refused by the policy; that is an error for the caller, not "0 rows" (§5.4).

The prototype gave the agent role all columns of `agent_runs` and `goal_plans`; the shorter column list of §14 was not probed.

## 20. Check against the security test list (draft v0.3)

| Row | Met by | Remark |
|---|---|---|
| S04-SEC-01 | §4.2, §4.3, §14 | Met, with (d), the two mock settings |
| -02 | §3.3 | Met. The records of the paid call stay; the answer does not |
| -03 | §4.1, §5.4 | Met. The agent process has a database string, but the adapter's request does not |
| -04 | §4.4 | Met |
| -05 | §13 | Met, with the one allowed search attribute |
| -06 | §3.1, §3.2 | Met: such a field is refused, not ignored |
| -07 | §3, §5.5 | Met: owner, timeout, budget, tier or right in a task → the whole plan is refused |
| -08 | §7.3 | Met |
| -09 | §5.1, §14, §16 | Met. The plan with its tasks is one row, so it cannot be stored in parts |
| -10 | §5.4, §5.5, §8, §9, §11.1 | Met. (d): settled from its own result (P). (e): terminate and late heartbeat (P); reset and orderly stop (U). (f): the monitor's start, only to settle, never with a quarantined event (P by hand, rest U) |
| -11 | §4.1, §4.3 | Met. 25 variants |
| -12 | §7.2, §7.3 | Met: a tool request older than its run never runs, the step is paid again and not counted (U); grant row, run found in the database, rights calculated again. Agent version, model ID, prompt revision and release are in the run row; the decision record points to it with its key and does not copy them |
| -13 | §7.4, §9.3, §9.4 | Met. (d) by the fixture, as the row now says |
| -14 | §7.1 | Met |
| -15 | §5.1, §6, §14, §16 | Met: the agent role has no right on `usage_settlements` ("or none"). It sees the keys of calls of the last 450 s in `model_calls`, and no text once a call is over (P) |
| S04-SPEND-01 | §5, §11.1 | Met |
| -02 | §5.3 | Met |
| -03 | §10 | Met. The 429 starts when less than one planning call is left, not at zero |
| -04 | §11, §11.1 | Met, if S04-P3 is yes |
| -05 | §11 | Met |
| -06 | §10 | Met |
| -07 | §11, §18 (A10) | Met: no route, constants pinned in CI, no agent right |
| S04-SEC-16 | §5.3 | Met (P in the prototype) |
| -17 | §5.6, §17.2 | Met: the row now has the points of §5.6 |
| -18 | – | Owner point S04-P7 |
| -19 | – | In another package, under way |

**Section 10 of the list ("what I would refuse outright"):** items 1 to 12 checked, also by the reviewer (review §1.3).

- 1: no adapter code, no flag.
- 2: model output reaches no SQL text, template or path. The valid structure is stored as JSON; its fields are not authority.
- 5: the lock is held in the reservation transaction; a settlement is the only way to lower a counter.
- 6: every unreadable fact is a no.
- 8: none. 10: none.
- 3, 4, 7, 9, 11, 12: nothing in this text does it. For 9: tool arguments and results are stored in a table under row security, not in a log or event. The reviewer accepted it, with conditions that §13, §14 and §16 meet and the data map (SR-138).

**Defaults of its section 8:** 2, 5, 7, 11 and 12 are used as written. 6 differs in one point, which the reviewer accepted: a budget pause and the automatic cancel are made by the system and leave an event, but no row in `audit_log`, because that table holds only commands of people. The event ledger is append-only too, and the API shows it. A person's resume leaves both. 1, 3, 4, 8, 9 and 10 are owner points.

## 21. Orchestrator defaults

They hold unless somebody objects.

| ID | Default |
|---|---|
| OD-1 | Tolerance 0. An overrun is charged in full, pauses the goal and is a monitor finding |
| OD-2 | One counter for the month, without tenant content |
| OD-3 | "Notify" means an event. A person's command also leaves an audit record; a change by the system does not (§20). No message |
| OD-4 | 2 counted attempts per call, then `blocked` |
| OD-5 | 25 injection variants in S04 |
| OD-6 | Ports and the long CI job are fixed first |
| OD-7 | No goal shows `completed` in S04 (as D-57) |
| OD-8 | A block cannot be cleared in S04, only paused, cancelled or ended by the deadline |
| OD-9 | One task at a time |
| OD-10 | Limits of §8 and §9.2. A change needs a review |
| OD-11 | The model's answer has no free text |
| OD-12 | An unknown outcome stays charged for good. It is decided only after the limit of the call, 150 s after the claim, on database time |
| OD-13 | The grant is the run row, no signed token (accepted by the reviewer; the owner sees it in S04-P6). The run is found in the database, never named by the agent side |
| OD-14 | A cap changes only by a dated owner section and a release. CI pins the three values |
| OD-15 | Decisions about tools go to `policy_decisions`, state changes to the ledger of events, people's commands to `audit_log` |
| OD-16 | A quarantined event stops all new work on its goal; settling money goes on |
| OD-17 | The app role may lock a tenant row through `effect_lock` (closes SR-122 for effects in the database) |
| OD-18 | No re-planning of a goal that is already `running` |
| OD-19 | An alert is a monitor finding from the database, not a log line |
| OD-20 | The monitor may start a workflow for a closed goal, only to settle an open call, and never for a goal with a quarantined event. In force only with the owner's dated section (S04-P1) |
| OD-21 | A cancellation from Temporal does not stop a model call; the database does |
| OD-22 | The mock's script and request file exist only in profile `test`; the file never gets into the evidence |

## 22. Points for the owner

All eight were accepted as recommended on 2026-12-27: S04-P1 is D-61, … S04-P8 is D-68. The table stays as it was put to the owner.

| # | Question | Recommendation | Alternative, and what it costs |
|---|---|---|---|
| **S04-P1** | May the program that talks to the model get its own, small database access (role `revenueos_agent`, string `REVENUEOS_AGENT_DATABASE_URL`)? It can read the text and details of goals that are being worked on at that moment, for any customer, and write the model's answer for those calls. Of all other goals it sees no text, and it cannot change a goal, a budget or a right. **The watcher program from S03** also gets to read a few more facts: whether a call has been settled and when its time ends, and the state a goal had before a budget pause. No amounts, no text. It may also start the work again for a goal that is already closed, only to record the money of a call that was still open. Your dated section covers both (D-27; the exact list is in §14) | Yes, both | No: it uses the normal access. Then a tricked model side could reach every goal of every customer, and only our program code, no longer the database, stops it from changing goals or budgets. Without the watcher's part: a cost overrun, or a call whose money was never recorded, does not show up in the watcher's report |
| **S04-P2** | The plan for S04 names a "real model adapter". May we leave out all code for a real AI provider until you have chosen one and approved spending? S04 then has the connection point and the practice model only | Yes, no code, no key, no switch | Build it now, switched off: more to check and a new large dependency, and it cannot be tried without spending money |
| **S04-P3** | A goal stopped because the money limit was reached. Who may let it go on when there is budget again? | One person with the role business owner. Supervisors not yet (as you ruled for other pauses), AI agents never | Two people: safer, but a customer with one owner can then only cancel |
| **S04-P4** | A customer enters a spending limit for a goal. Should that limit also stop the goal if it is lower than your 500 rupees? | Yes, the lower one counts | No: a goal could spend more than the customer entered |
| **S04-P5** | Should the deadline also end goals that are running, or blocked and waiting for an answer? You ruled this for goals that are waiting, planning or paused (D-56). Because nothing is shown as "completed" yet, a test goal that finished all its tasks also ends as "failed" at its deadline | Yes | No: such goals stay open for ever unless somebody cancels them |
| **S04-P6** | Do you accept the four written basic decisions that S04 builds on? They are still marked "Proposed": tools only through a gate that says no by default (ADR-005), the model behind an exchangeable connection (ADR-007), no private text in logs (ADR-010), only people approve risky things (ADR-011). One point differs from the words of the blueprint: the right to use a tool is a row in our database, not a signed "token" (§11.2). It can do everything the token should do, and there is no secret that can be stolen | Yes, before the first S04 code | Accept them at the end of S04: a later "no" to one of them means rebuilding finished work. A signed token instead of the row: one more key to protect, and no gain that we or the reviewer can see |
| **S04-P7** | The exception for the three upload-size tests ends with S03. They test an entry server in front of the system, which does not exist yet. May the exception go on until the S04 gate is signed off, i.e. hold for S04 as well? | Yes. The system's own size limit stays tested in every gate | Build an entry server now: extra work for something that S10 decides |
| **S04-P8** | 4 of the 8 GitHub checks are required for `main`. Shall the others, and the new S04 crash test, become required before the S04 merge? | Yes, one visit to the settings at the end of S04 | No: only the coordinator's care ensures that they are green |

## 23. Open risks

1. **The gateway was not probed.** Registry, decisions, records and tools are design only (§19). The same holds for the 429, the resume, the 7-day cancel, the price table, the restart by the monitor and the stop of our own agent process.
2. **SR-137, open, due with the real adapter (row S04-SEC-20): the agent process counts the tokens.** If it is taken over, it can report too few, but not too many: a number that no call can have charges the full estimate and no more (SR-143). One goal still stays under its own cap, because the number of calls is bounded. The day and month caps are then not reliable. With the mock no money moves. Before a real adapter: the provider key is not in the agent process, a gateway enforces the claim, and the charge comes from the provider's own count or is the full estimate.
3. **A stop can cost money.** Each pause during a call charges one full estimate. A person who pauses again and again uses up their own goal's limit, not more.
4. **Every reservation of all tenants waits for one row.** Good for 50 at once on one computer. Not measured with network delay or under a slow disk.
5. A person's roles are those at the time the goal was made. Taking a role away has no effect on running goals before S09.
6. The patch name per turn is unusual. It depends on how the SDK handles `patched` (1.38.0). An update of the SDK must run probe G again; `taken_over.json` alone does not show it.
7. **Temporal has no login** (OPEN-04). A local program can terminate a workflow or start it again. It can no longer end or charge a running call (§5.4). It can still settle a reserved call before the agent process claims it: nothing is charged and no attempt is counted, but the goal does not get on. It can also read tenant and goal IDs.
8. Whether the number of bytes is a safe upper limit for tokens is true for the mock. For a real provider it must be checked, including what the provider adds by itself.
9. Values in §8 and §9.2 are proposals without measurements of a real model.
10. Not measured: the gate with all S04 rows; the cost of the open-run policies with many runs (they use primary keys).
11. **SR-138, open, due before the S04 gate:** the eight new tables and `goals.requested_roles` are not in the data map: class, readers, retention, and what happens to them when a goal is deleted. Package A13. Before the first tool that can return personal data (S05) it must be decided for that tool too.
12. A lost agent process now delays the next call of its goal by up to 150 s. Accepted as the price of SR-134.
13. **SR-139, fixed (ae2273a), closes with a green hosted S03 gate:** the S03 gate failed on `main` in W9 (recovery after a frozen Temporal took longer than 120 s). The cause was the start of a worker in `apps/workers`, not the workflow, the activities or the relay, so §2, §9 and §15 stay as they are.
14. A process that takes over the agent role can hold back single goals (§14). The monitor shows it; an operator has to stop the process.

## 24. Dated additions

### 24.1 2026-12-31: a suspension waits for the running effects only (SR-153)

This replaces "a suspension waits for the running effect (at most 5 s)" in §9.3 and adds one step to §5.3. The text above stays as it was.

**What was wrong.** The sentence holds for one effect. PostgreSQL gives a new `FOR SHARE` lock although an `UPDATE` of the same row is waiting. So while effects of one tenant overlap, a suspension can wait without end. The security reviewer measured it: from 8 effects at once, more than 30 s in most runs. `lock_timeout` did not end the wait, because each single wait is short (`S04_SECURITY_REVIEW.md` §50). What holds, before and now: no effect follows a committed suspension.

**The change.** A gate per tenant in front of the row: the advisory lock `(5002, h)`. The gate and the row are taken by one function, `share_tenant` in `persistence/advisory_locks.py`; `hold_tenant_gate` is the other side. `h` is the first 4 bytes of SHA-256 over the 16 bytes of the tenant ID, signed, highest byte first. PostgreSQL gives such a lock in the order of asking.

| Who | Order |
|---|---|
| Effect (`lock_goal_for_effect`) | goal `FOR UPDATE`, **gate shared**, tenant `FOR SHARE`, then the statement after the locks |
| Change of the status (`revenueos-seed set-tenant-status`, and `revenueos-seed tenants`, which sets the seeded status again) | **gate alone**, then the write |

- **Lock order everywhere: goal, tenant (gate, then row, both shared), tenant-day, month.** The gate comes before the row on both sides, otherwise they can deadlock.
- **How long a suspension waits:** until the effects that are in the gate have ended. Their transactions end after 5 s at the latest (`transaction_timeout`).
- **Effects that ask while a suspension waits** wait behind it and hold their goal meanwhile. Each has its own limit of 5 s; one that runs out has changed nothing and is tried again by Temporal. A pause of such a goal waits as well, or gets a 503 after 5 s.
- **The command has a limit of its own:** `lock_timeout` 10 s for each lock. If it runs out: exit 2, `seed_refused:busy`, nothing is stored. It then names the session in the way: pid, role, and since when. PostgreSQL does not show the owner role when a transaction of another role began, so the time is a bound: a transaction that had the gate when the command asked, and still has it. Who has only a lock on a row is named with "may be", because PostgreSQL does not show whether that lock is in the way; an insert has one that is not. It never shows the text of a statement. It prints a query for an administrator that names exactly the sessions the command waits for, while it waits. It ends no session itself, and no role of ours gets `pg_signal_backend`. After Ctrl-C, SIGTERM or a lost connection while it waits, nothing is stored either, and it says so with `stopped` or `database`. After SIGKILL there is no message, and nothing is stored. PostgreSQL does not notice a lost client while it waits for a lock, so the request of a killed command stays in the queue for up to 10 s, and new effects of that tenant wait behind it. Only if the end falls into the commit itself does the command not know: exit 3, `seed_unclear`, look at the status.
- **One path without the gate brings the long waits back** (measured on model tables in the design reviewer's check of the lock order of S04 to S09: with half of 8 effects past the gate, 1.5 s). So `tests/ci/check_shared_rows.py`, part of `make scan-source`, refuses any other place in `apps/`, `packages/` or `infra/local/` that locks `tenants` or takes an advisory lock.
- **Later stages use the same form:** `SharedRow` in the same module is made for the platform's row (S07) and the users' (S09). Only the tenant is built.
- **Not changed:** `effect_lock` and the row lock. They are what keeps an effect from following a suspension. The gate only puts both sides in order.

**Negative cases:** a suspension behind overlapping effects commits; an effect that asks after a waiting suspension does not pass it and then answers `tenant_not_active`; a second request in the same transaction does not wait for the suspension in between (`run_tool` takes the locks twice); another tenant does not wait; a lock that is never free ends the command and changes nothing.

**Who may take an advisory lock: only the app and the owner role.** By default PostgreSQL lets every role take every advisory lock. The security reviewer showed that a busy session can hold one without end: `statement_timeout`, `idle_session_timeout` and `transaction_timeout` do not end it, and a session can switch its own limits off. So a relay, purge, monitor or agent process that was taken over could stop the effects and the suspension of a tenant. The gate relies on these rights:

| Role | May execute |
|---|---|
| `revenueos_app` | `pg_advisory_xact_lock_shared(integer, integer)`, and `pg_advisory_xact_lock(integer, integer)`, which S05 needs for its identity lock |
| the owner of the database | `pg_advisory_xact_lock(integer, integer)` |
| every other role, and `PUBLIC` | none of the 16 functions that take an advisory lock. Releasing one's own stays open to all |

- **These rights are a proposal** until the owner has approved the pull request that carries this section. Until then the step runs on throwaway databases only.
- **The step:** `s04-operator.sh lock-rights`, as the superuser over the socket of the container, in both databases. It reads the rights back in the same run and fails if one is too many or too few: without a superuser PostgreSQL only warns and ends without an error. On a throwaway stack `before-migration` does it too. On the owner's own database it refuses without the word `REVENUEOS_SR153_RIGHTS_APPROVED=yes`, which no program sets, as with the agent role.
- **The shared form goes only to a role that may lock the row behind the gate shared.** The catalog takes that from the same grant (`tenants.effect_lock`), so the two cannot differ. A later role with such a grant gets the form with it.
- **The check:** `role_catalog.py` holds the rights and all 21 functions of PostgreSQL 17 with "advisory" in their name. A right too many or too few is a difference, and so is a function that is not in the list, as a new version of PostgreSQL could bring it. `after-migration` compares all of it. It has to run again after a restore and after an upgrade of PostgreSQL.
- **New code on a database without the step:** the relay, the activity worker, the agent worker, the monitor and the purge command compare before they do anything. They refuse to start (exit 3) and name the step. `make worker` starts nothing and `make migrate` changes nothing. No effect fails half way. Old code on a database with the step works: it takes no advisory lock.
- **Negative cases:** each of the five other roles gets `permission denied` for all 16 functions; the app role for the session forms and for the forms with one number; a right given back to `PUBLIC`, or to one role, is named by `after-migration` and stops the programs.

**What the gate does not do:**

1. SQL that changes a tenant without the gate can still wait without end. An operator uses the command.
2. While programs with and without this change run side by side, the old ones pass the gate. All of them have to be restarted.
3. The app role itself can still hold a gate too long, but only with an open transaction. Its programs set limits for that; a taken-over program could leave them out. It could already do the same with the row lock.

### 24.2 2026-12-31: every refusal of the effect guard means no (SR-156)

`lock_goal_for_effect` refuses for one of three reasons today. S07 brings more. Before this change the gateway turned the reasons into two facts, "tenant active" and "held", so a new reason would have counted as "all well" and the tool would have run. For the three reasons of today nothing changes.

- **One fact.** The policy gets `effect_allowed`. Only `true` passes. Every refusal is `false`, also one that nobody here knows.
- **One word.** `NotAllowed.outcome` gives the outcome of the caller: the reason itself for the three that are an outcome too, and `held` for every other one. So the workflow waits, and nothing is changed. The real reason is in the log, as `reason_code`.
- **`run_tool` is the exception to "nothing is changed".** After a refusal it writes `deny` with `goal_not_active`, as before, and the request of the model is used up. Whether a reason of S07 may do that is S07's decision.
- **What ends a goal passes over named reasons.** The deadline and the end of a budget pause pass over `held` and nothing else. A new reason stops them until somebody adds it to `_NO_BAR_TO_AN_END`.
- **A new reason with a word of its own** needs a new value in `RunOutcome` and `SnapshotOutcome`, which is a change of the contracts, and an entry in `effect_guard._WORDS`. Do not reuse a word that is there: `stopped` in `RunOutcome` is a model call that was stopped.

`test_refusal_reasons_db.py` runs all reasons, and two that nobody knows, through every caller. It fails if there is a new caller.
