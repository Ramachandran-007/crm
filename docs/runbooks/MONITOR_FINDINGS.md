# Runbook: what the monitor reports, and what to do

**For:** the person who runs the local stack. **Applies to:** profiles `local` and `test` (S03, S04). **Design:** `docs/architecture/S03_WORKFLOW_DESIGN.md` section 8 and `docs/architecture/S04_PLANNER_DESIGN.md` section 11.1.

The monitor compares the goals in PostgreSQL with the workflows in Temporal, and it looks at the money of the model calls. It repairs one thing only: it starts a missing workflow. Everything else it reports, and a person decides.

The findings about money and budgets are in section 3.1. How budgets, pauses and blocked goals work in daily use is in `MODEL_CALLS_AND_BUDGETS.md`.

The `temporal` commands and the monitor's answers were tried on throwaway stacks on 2026-12-26 and, with S04, on 2026-12-30.

## 1. Prepare the terminal

Run everything from the top folder of the repository. Paste this once into each new terminal. It only defines two short names and runs nothing:

```bash
tctl() { infra/local/run-with-env.sh --stack local compose exec -T temporal temporal "$@"; }
monitor_once() {
  infra/local/run-with-env.sh --stack local --db dev --dsns monitor \
    env REVENUEOS_TEMPORAL_ADDRESS=127.0.0.1:57233 .venv/bin/revenueos-monitor --once
}
```

- If you started Temporal with its web page (`PROFILE=workflow-ui`), write `temporal-ui` instead of the first `temporal` in `tctl`.
- If you changed `TEMPORAL_HOST_PORT`, use your port instead of 57233.

## 2. Ask the monitor

```bash
monitor_once; echo "exit $?"
```

`make worker` also runs the monitor, once a minute. Its lines then appear in that terminal.

| Exit | Meaning | Do |
|---|---|---|
| 0 | Nothing found | Nothing. But see section 5 |
| 4 | At least one finding | Look at the lines with `"event":"finding"`. The word after `"finding"` is the heading in section 3 |
| 1 | **Could not check.** This is not a clean result | Section 4 |
| 2, 3, 7 | The monitor did not start | Section 4 |

Each finding has a `tenant_id` and a `goal_id`, with two exceptions: `unknown_workflow` has neither, and `model_calls_lost` never has a `goal_id`. The **workflow ID** is always `goal/<tenant_id>/<goal_id>`. Where a command below says `<ID>`, put that in.

## 3. The findings

### `missing_workflow`

- **Means:** an open goal had no running workflow. With `"outcome":"started"` the monitor has just started it.
- **Look at:** `outcome`.
- **Do:** `started`: run `monitor_once` again; the finding must be gone. `not_started`: look at `error_code` and use section 4. If the same goal comes back again and again, something is ending its workflow: tell the developers.

### `workflow_closed_early`

- **Means:** the workflow says it is finished, but there is still work for it. The monitor does not start it again, because this should never happen, and a new workflow in every round would hide it. There are two cases:
  - **The goal is still open.** It stands still.
  - **The goal is closed** (`cancelled`, `failed` or `completed`), but the money of one of its model calls was never recorded. Then `settlement_missing` names the same goal. The goal itself is not affected. The full estimate of the call, 4 rupees 10 paise, stays charged, so no limit can be passed because of it.
- **Look at:** `tctl workflow describe -w <ID>`. Is the type `GoalWorkflow` and the task queue `goal_control`?
- **Do**, in both cases:
  - Another type or queue: a foreign program used the ID. Find it and stop it, as in `foreign_workflow`.
  - Both are right: check that only one database is used with this Temporal (section 6). If so, it is a bug: keep the output of `tctl workflow show -w <ID> --detailed` and tell the developers.
  - Temporal forgets the finished workflow after 24 hours, so keep its history before that. Then the monitor starts a new one by itself: an open goal goes on, and for a closed goal the new workflow only records the money and ends. Do not start or delete a workflow by hand to be faster.

### `foreign_workflow`

- **Means:** a workflow that is not ours is running under the ID of a real goal. The goal stands still, because only one workflow can run under an ID. On a local stack, another program on this computer did it.
- **Do, in this order:**
  1. Look at type, task queue and start time, then at who started it:
     ```bash
     tctl workflow describe -w <ID>
     tctl workflow show -w <ID> --detailed | grep identity
     ```
  2. Find that program and stop it. Otherwise it comes back.
  3. End the foreign workflow:
     ```bash
     tctl workflow terminate -w <ID> --reason foreign_workflow
     ```
  4. Run `monitor_once` twice. The first run starts the right workflow, so it reports `missing_workflow` with `started` and exit 4. The second run must no longer name this goal. If `make worker` is running, its own monitor may be faster (it looks once a minute). Then the first run already finds nothing for this goal, and the line with `started` is in that terminal.

### `orphan_workflow`

- **Means:** a workflow is running, but its goal ended more than two hours ago or is not in this database.
- **Look at:** are the workers running (`make worker`)? Is this the right database (section 6)? Was the database emptied while Temporal kept its data?
- **Do:** start the workers. The workflow then looks for its goal and ends by itself, within an hour at the latest. If it is still there and the database is the right one: `tctl workflow terminate -w <ID> --reason orphan_workflow`. No goal is lost by this.

### `unknown_workflow`

- **Means:** a workflow is running whose ID is not the ID of a goal. The line shows the ID; unusual characters are replaced by `?`.
- **Look at:** `tctl workflow list --query "ExecutionStatus = 'Running'"` shows the exact ID, the type and the start time.
- **Do:** it does no harm to any goal. Find out which program started it. If nobody needs it: `tctl workflow terminate -w <exact ID> --reason unknown_workflow`.

### `workflow_task_failing`

- **Means:** the worker takes the workflow of an open goal, but has failed three times in a row at the same place. Either our code fails, or the workflow was started with an input that our code cannot read. The goal stands still. Temporal goes on trying by itself, and nothing is lost.
- **Look at:** was the worker code changed a short time ago? The last lines of `tctl workflow show -w <ID> --detailed` name the type of error, not the reason. `invalid_input` means that the start input could not be read.
- **Do:**
  - Worker code was changed: follow `WORKFLOW_VERSIONING.md`, section 5. As soon as the right code runs, the workflow goes on by itself. Do not terminate it.
  - No worker code was changed: another program probably started this workflow, with an input that ours cannot read. Nothing in the database was changed by it. End it:
    ```bash
    tctl workflow terminate -w <ID> --reason workflow_task_failing
    ```
    Then run `monitor_once` twice. The first run starts the right workflow, so it reports `missing_workflow` with `started` and exit 4. The second run must no longer name this goal. If `make worker` is running, its own monitor may be faster (it looks once a minute). Then the first run already finds nothing for this goal, and the line with `started` is in that terminal. If the finding comes back, a foreign program starts it again: find it and stop it, as in `foreign_workflow`.

### `workflow_not_running`

- **Means:** the workflow of an open goal has had work to do for more than five minutes, and no worker has taken it. The goal stands still.
- **Look at:** is the workflow worker running (`make worker`)? Does it write lines with `waiting for Temporal`? Is it connected to the same Temporal as the monitor?
- **Do:** start the workers. The workflow then goes on by itself. Run `monitor_once` again; the finding must be gone.

### `quarantined`

- **Means:** the relay has stopped delivering one event for good. Later events of the same goal wait behind it. Other goals are not affected.
- **Look at:** the relay's line with the same `event_id` and `"alert":"event_quarantined"`. `error_code` says why:
  - `event_invalid`, `event_not_found`, `aggregate_not_found`, `predecessor_missing`: the event does not fit the data.
  - `dispatch_timeout`, `db_error`, `consumer_error`: delivery failed eight times.
  - no code (`sweep_quarantined`): the relay died again and again on this event.
- **Do:** tell the owner and the developers, with the `event_id`. **Nobody may release the event (D-59), also not by hand in the database.** The goal can still be paused or cancelled: the line names it. The finding stays.

### `waiting_too_long`

- **Means:** an event has waited for more than one hour.
- **Look at:** is the relay running? What do its last lines say?
- **Do:**

| The relay's line | Do |
|---|---|
| No relay is running | `make worker` |
| `temporal_unavailable` | Start Temporal: `make up PROFILE=workflow`. The relay goes on by itself after at most one minute |
| `db_unavailable` | Start PostgreSQL: `make up`. The relay goes on by itself |
| `"outcome":"refused"` with `temporal_invalid_argument` | This workflow has too many waiting messages. Start the workers. The event is tried again every 5 minutes |
| `"outcome":"refused"` with another code | Keep the line and tell the developers. The event is tried again every 5 minutes and is not lost |

### `published_without_inbox_row`

- **Means:** the database says that an event was delivered, but the receipt is missing. This should never happen.
- **Do:** change nothing. Tell the developers the `event_id`. The workflow reads its goal at least once an hour, so the goal itself goes on.

### `deadline_overdue`

- **Means:** a goal's deadline passed more than 15 minutes ago, and it is not marked `failed`.
- **Look at:** are the workers running? Are there lines with `waiting for Temporal`? Does `tctl workflow query -w <ID> --type state` answer, and does it say `"parked":true`?
- **Do:** start what is missing. `parked` means that the database could not be used ten times in a row; the workflow tries again every 5 minutes. If everything runs and the finding is still there after an hour, use section 5.

### `accepted_too_long`

- **Means:** a goal has been accepted for more than an hour, and nobody has begun to work on it.
- **Look at and do:** the same as for `deadline_overdue`. If `waiting_too_long` is reported too, solve that first.

### 3.1 The findings about money and budgets (S04)

In S04 the model is a mock, so no real money is lost in any of these cases. Treat them as if it were real: from the first real provider on, it will be.

**Never change an amount, a settlement or a counter in the database by hand.** An amount that is charged too high is the safe side: it can stop work too early, but it can never let a goal spend more than allowed.

### `settlement_missing`

- **Means:** a model call should have been over at least 15 minutes ago, and nobody has recorded what it cost. Until then its full estimate, 4 rupees 10 paise, counts as used. If the goal is open, it does not ask the model again before this is done.
- **Look at:** the status of the goal, and whether another finding names the same goal.
- **Do:**

| You see | Do |
|---|---|
| Only `settlement_missing`, the goal is open | Is `make worker` running, with all its programs? Start it. The workflow records the money by itself, within an hour at the latest. If everything runs and the finding is still there after an hour: tell the developers |
| Also `missing_workflow` with `started` | The monitor has just started a workflow for it, also if the goal is closed. Run `monitor_once` again after a minute: both must be gone. If the workers are not running, start them first |
| Also `workflow_closed_early` | Do what that entry says |
| Also `quarantined` or `waiting_too_long` | Solve that one first. For a goal with a quarantined event the monitor starts no workflow (D-59). If the goal has no workflow any more, the estimate stays charged and this finding stays. That is right: change nothing |

### `cost_overrun`

- **Means:** a model call has cost more than the 4 rupees 10 paise that were reserved for it. All of it is charged. If the goal was at work, it was paused (`paused_budget`, reason `cost_overrun`). With the prices and size limits of S04 this cannot happen, so one of them is wrong.
- **Look at:** the activity worker's line `a model call is settled` with this `goal_id` and `"outcome":"overrun"`. Its `charged_minor` is the amount in paise. The other calls of this goal: `calls_of`, in `MODEL_CALLS_AND_BUDGETS.md`, section 1.
- **Do:**
  1. Stop `make worker` (Ctrl-C). The next calls could also cost more than was reserved.
  2. Tell the owner and the developers the `goal_id` and the amount. Start the workers again when they have found the reason.
  3. Do not resume the goal before that. You can cancel it at any time.
- **How long you see it:** as long as the goal is open, and at least 7 days. The monitor ends with exit 4 all this time, on purpose. You cannot switch it off.

### `model_calls_lost`

- **Means:** in the last 24 hours many model calls ended without a usable bill: the agent worker died or hung during the call, or the numbers in the answer were impossible. Each one is charged with its full estimate for good, because it may have cost something. One such call is normal after a crash. This finding comes from 10 calls of one customer, or 20 of all customers together.
- **Look at:** `count` is the number of calls. With a `tenant_id` it is one customer. Without, it is all of them. Both lines can come together. Then look at the lines of the agent worker: does it end again and again?
- **Do:**
  - The number still grows: stop `make worker` (Ctrl-C), because every further call costs money and brings nothing. Tell the developers, with the last lines of the agent worker.
  - The number does not grow and you know the reason, for example a restart of the computer: nothing. The finding goes away by itself when the calls are older than 24 hours.

### `budget_pause_overdue`

- **Means:** a goal has been in `paused_budget` for more than 7 days and 2 hours. It should have been cancelled automatically after 7 days. Goals of a suspended customer are not reported.
- **Look at:** is `make worker` running? Does another finding name the same goal? Does `tctl workflow query -w <ID> --type state` answer, and does it say `"parked":true`?
- **Do:** start what is missing, and solve the other finding first. The workflow looks at least once an hour and then cancels the goal by itself. If the finding is still there after an hour, a person can cancel the goal: `MODEL_CALLS_AND_BUDGETS.md`, section 1. Resuming it is refused, because the 7 days are over.

### `budget_pause_state_invalid`

- **Means:** a goal is in `paused_budget`, but the database does not know which state it had before. The database itself forbids this, so it can only come from a changed database or a bad backup.
- **Look at:** was the database restored or changed by hand?
- **Do:** tell the developers the `goal_id`. Do not correct the row by hand. The goal cannot be resumed (409), but a person can cancel it, and make a new one.

### `spend_window_conflict`: only a log line, not a finding

**The monitor does not report this one.** The activity worker writes it, in the terminal of `make worker`: a line with `"level":"ERROR"` and `"event":"spend_window_conflict"`, with `tenant_id` and `goal_id`.

- **Means:** two programs count the days and months of the budgets in different time zones. The goal in the line was paused (`paused_budget`), although there may be enough money. The API answers 503 to new goals and to a resume from `paused_budget`.
- **Do:** `MODEL_CALLS_AND_BUDGETS.md`, section 5.

## 4. When the monitor could not check

| Line | Do |
|---|---|
| `check_failed` with `temporal_not_connected` or `temporal_timeout` | Start Temporal: `make up PROFILE=workflow`, then ask again |
| `check_failed` with `database_unavailable` | Start PostgreSQL: `make up`, then ask again |
| `check_failed` with another code | Ask again once. If it stays, tell the developers the code |
| `startup_refused:config:<NAME>` (exit 2) | The setting `<NAME>` is missing or wrong. If the name begins with `ANTHROPIC_`, `OPENAI_` or the like, your terminal has a setting of an AI provider: see `infra/local/README.md`, "S04: a terminal with the key of an AI provider" |
| `profile_safety_refused:<check>` (exit 3) | A safety check failed, for example the monitor role is not exactly as reviewed. Do not work around it. For `db_role`, run the `after-migration` step in `infra/local/README.md`: it names the difference |
| `startup_refused:db_unavailable` (exit 7) | Start PostgreSQL: `make up` |
| `"error_code":"still_waiting"` (exit 10), as the last line of any program | See below |

### `still_waiting` (exit 10)

- **Means:** the program was told to stop, or its work ended with an error, but 20 seconds later the database or Temporal still had not answered. So it ended itself without waiting any longer. A normal stop is exit 0 and takes a few seconds; for the agent worker up to 12, if a question to the model is open. If the terminal itself does not take any more output, the line can be missing.
- **What about the work:** nothing is lost and nothing is done twice, as after a crash. A question to the model that was open is charged with its full estimate, 4 rupees 10 paise, and may be asked again.
- **Look at:** `docker ps`. Does one of the containers show `(Paused)` or `(unhealthy)`? Does the computer have free memory and disk space? If the line has an `exc_type`, that is the error which ended the work first.
- **Do:** paused: `docker unpause <name>`. Not healthy: `make down`, then `make up PROFILE=workflow`; the data stays. Then `make worker` again. If it happens again without a reason that you can see, tell the developers the line.

## 5. What the monitor does not see

- **A step that cannot be done.** The monitor sees when the workflow itself stands still (`workflow_task_failing`, `workflow_not_running`), but not when only the activity worker or the agent worker is missing, or a step fails again and again. Later the goal may show up as `deadline_overdue`. If a goal does not move and the monitor finds nothing: are all three workers running? Does `tctl workflow query -w <ID> --type state` say `"parked":true`? Then see `deadline_overdue`.
- **Goals that wait for a person.** A goal in `blocked`, `paused` or `paused_budget` is no fault, so there is no finding for it.
- **Two time zones in the budgets.** `spend_window_conflict` is only in the lines of the activity worker (section 3.1).
- **Goals of a suspended customer.** They stand still on purpose (D-54). The monitor reports no deadline for them.
- **Itself.** Nobody is told when the monitor stops. Look now and then whether it still writes a line every minute.

## 6. One database for one Temporal

The databases `dev` and `test` of the local stack share one Temporal. Do not run `make worker DB=dev` and `make worker DB=test` at the same time, and do not change from one to the other while workflows are open: the workers would look for the goals in the wrong database and end their workflows. The result is `orphan_workflow` in one database and `workflow_closed_early` in the other.
