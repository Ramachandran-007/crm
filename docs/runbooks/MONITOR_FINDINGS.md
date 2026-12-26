# Runbook: what the monitor reports, and what to do

**For:** the person who runs the local stack. **Applies to:** profiles `local` and `test` (S03). **Design:** `docs/architecture/S03_WORKFLOW_DESIGN.md` section 8.

The monitor compares the goals in PostgreSQL with the workflows in Temporal. It repairs one thing only: it starts a missing workflow. Everything else it reports, and a person decides.

**UNVERIFIED** marks a command that nobody has run in exactly this form yet, because it needs the finished S03 processes and the local stack with migration 0004. The `temporal` commands and the monitor's answers were tried on a throwaway stack on 2026-12-26.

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

Each finding has a `tenant_id` and a `goal_id`; only `unknown_workflow` has neither. The **workflow ID** is always `goal/<tenant_id>/<goal_id>`. Where a command below says `<ID>`, put that in.

## 3. The findings

### `missing_workflow`

- **Means:** an open goal had no running workflow. With `"outcome":"started"` the monitor has just started it.
- **Look at:** `outcome`.
- **Do:** `started`: run `monitor_once` again; the finding must be gone. `not_started`: look at `error_code` and use section 4. If the same goal comes back again and again, something is ending its workflow: tell the developers.

### `workflow_closed_early`

- **Means:** the workflow says it is finished, but the goal is still open. The monitor does not start it again, because this should never happen.
- **Look at:** `tctl workflow describe -w <ID>`. Is the type `GoalWorkflow` and the task queue `goal_control`?
- **Do:**
  - Another type or queue: a foreign program used the ID. Find it and stop it, as in `foreign_workflow`.
  - Both are right: check that only one database is used with this Temporal (section 6). If so, it is a bug: keep the output of `tctl workflow show -w <ID> --detailed` and tell the developers.
  - Temporal forgets the finished workflow after 24 hours. Then the monitor starts a new one. Until then the goal stands still.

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
| No relay is running | `make worker` (UNVERIFIED) |
| `temporal_unavailable` | Start Temporal: `make up PROFILE=workflow` (UNVERIFIED). The relay goes on by itself after at most one minute |
| `db_unavailable` | Start PostgreSQL: `make up`. The relay goes on by itself |
| `"outcome":"refused"` with `temporal_invalid_argument` | This workflow has too many waiting messages. Start the workers. The event is tried again every 5 minutes |
| `"outcome":"refused"` with another code | Keep the line and tell the developers. The event is tried again every 5 minutes and is not lost |

### `published_without_inbox_row`

- **Means:** the database says that an event was delivered, but the receipt is missing. This should never happen.
- **Do:** change nothing. Tell the developers the `event_id`. The workflow reads its goal at least once an hour, so the goal itself goes on.

### `deadline_overdue`

- **Means:** a goal's deadline passed more than 15 minutes ago, and it is not marked `failed`.
- **Look at:** are both workers running? Are there lines with `waiting for Temporal`? Does `tctl workflow query -w <ID> --type state` answer, and does it say `"parked":true`?
- **Do:** start what is missing. `parked` means that the database could not be used ten times in a row; the workflow tries again every 5 minutes. If everything runs and the finding is still there after an hour, use section 5.

### `accepted_too_long`

- **Means:** a goal has been accepted for more than an hour, and nobody has begun to work on it.
- **Look at and do:** the same as for `deadline_overdue`. If `waiting_too_long` is reported too, solve that first.

## 4. When the monitor could not check

| Line | Do |
|---|---|
| `check_failed` with `temporal_not_connected` or `temporal_timeout` | Start Temporal: `make up PROFILE=workflow` (UNVERIFIED), then ask again |
| `check_failed` with `database_unavailable` | Start PostgreSQL: `make up`, then ask again |
| `check_failed` with another code | Ask again once. If it stays, tell the developers the code |
| `startup_refused:config:<NAME>` (exit 2) | The setting `<NAME>` is missing or wrong |
| `profile_safety_refused:<check>` (exit 3) | A safety check failed, for example the monitor role is not exactly as reviewed. Do not work around it. For `db_role`, run the `after-migration` step in `infra/local/README.md`: it names the difference |
| `startup_refused:db_unavailable` (exit 7) | Start PostgreSQL: `make up` |

## 5. What the monitor does not see

- **A step that cannot be done.** The monitor sees when the workflow itself stands still (`workflow_task_failing`, `workflow_not_running`), but not when only the activity worker is missing or a step fails again and again. Later the goal may show up as `deadline_overdue`. If a goal does not move and the monitor finds nothing: are both workers running? Does `tctl workflow query -w <ID> --type state` say `"parked":true`? Then see `deadline_overdue`.
- **Goals of a suspended customer.** They stand still on purpose (D-54). The monitor reports no deadline for them.
- **Itself.** Nobody is told when the monitor stops. Look now and then whether it still writes a line every minute.

## 6. One database for one Temporal

The databases `dev` and `test` of the local stack share one Temporal. Do not run `make worker DB=dev` and `make worker DB=test` at the same time, and do not change from one to the other while workflows are open: the workers would look for the goals in the wrong database and end their workflows. The result is `orphan_workflow` in one database and `workflow_closed_early` in the other.
