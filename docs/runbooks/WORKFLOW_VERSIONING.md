# Runbook: changing the workflow code safely, and going back

**For:** sections 1 to 4, whoever changes `packages/orchestrator/src/revenueos_orchestrator/goal_workflow.py`; sections 5 and 6, the person who runs the stack. **Design:** `docs/architecture/S03_WORKFLOW_DESIGN.md` section 10.

**Why this matters.** A goal's workflow can stay open until the goal's deadline, for months. When a worker restarts, it repeats the workflow's code against the recorded list of what already happened, the *history*. If the new code would have done something else, the workflow stops. It is not lost and it does not fail, but it stands still until the code fits again.

**UNVERIFIED** marks a step that nobody has tried yet. The other commands of sections 5 and 6 were run on 2026-12-30, on a throwaway copy of the local stack.

## 1. Does my change need `workflow.patched`?

| Change in the workflow code | `patched` needed? |
|---|---|
| Another activity, one more or one fewer, another order | **Yes** |
| A new or removed `sleep`, timer or `wait_condition` with a time limit | **Yes** |
| A condition that decides whether one of these happens | **Yes** |
| A new reason to continue as new or to end | **Yes** |
| How long a timer runs (`timers.py`) | No |
| The inside of an activity (`activities.py`) | No. But its name, its input and its answer must still fit old histories |
| Comments, names of local variables | No |

Not sure? Treat it as "yes". The replay test (section 3) is the judge.

## 2. How to write the change

```python
if workflow.patched("short_name_of_the_change"):
    ...  # the new way
else:
    ...  # the old way, unchanged
```

1. Use a new name for each change. Never use a name again. Only small letters, digits and `_`, a letter first, at most 64 characters (`^[a-z][a-z0-9_]{0,63}$`). Write the name directly into the call, `workflow.patched("…")`, not through a variable or a constant.
2. Leave the old way exactly as it was.
3. Record a new history that takes the new way (section 3).
4. Run the replay test. Old and new histories must pass.

**Why the rule for names:** the SDK notes the name of each patch in the history, in the search attribute `TemporalChangeVersion`. `tests/ci/check_history_files.py` accepts this one attribute, and only with names of this form that it finds in a `workflow.patched("…")` of the orchestrator's code. One change is an exception: S04 asks at every turn with a name that has the number of the turn in it, `s04-plan-1`, `s04-plan-2` and so on, up to four digits. These names are accepted as long as the code has the call that puts them together. Any other name, search attribute or marker is a finding. Do not remove the attribute from the file by hand.

## 3. Record and replay histories

A history file is `packages/orchestrator/tests/histories/<contract version>/<case>.json`. It comes from a real run with made-up data on a throwaway stack.

**Record.** It writes only cases that have no file yet:

```bash
.venv/bin/python packages/orchestrator/tests/record_histories.py
```

Record: a normal run, pause and resume, cancel, deadline, a repeated attempt, parked, continue as new. After a patch, also a run that takes the new way.

**Rules for the files:**

- Only add files. Never change or delete one, also not to make a test pass.
- They are public. They must not hold a computer name, a person's name or folder, a password or the text of a goal.
- Look at each new file yourself before you commit it.

**Replay.** It needs no Temporal server:

```bash
.venv/bin/python -m pytest -c packages/orchestrator/pyproject.toml packages/orchestrator/tests -q -k replay
```

If it says `NondeterminismError`, the change needs `patched`, or the old way was changed. Correct the code. Never "correct" the history.

**Check the files:**

```bash
make scan-source
```

## 4. When may the old way go?

**In S03: never (default OD-12 of the design). Leave every `else` branch in the code.** History files are never deleted, and every file must pass the replay test. Without the old way, the files from before the change would fail. How old files and branches are retired is decided in S10.

When that is decided, these steps are needed, each in its own change:

1. **Look for open workflows from before the change.** Put in the time at which the last old worker stopped, in UTC. (`tctl` is defined in `MONITOR_FINDINGS.md`, section 1.)
   ```bash
   tctl workflow count --query "ExecutionStatus = 'Running' AND WorkflowType = 'GoalWorkflow' AND StartTime < '2026-12-31T12:00:00Z'"
   ```
   The answer must be `Total: 0`. The monitor does not show this number.
2. **Remove the old way:** replace the `if`/`else` by `workflow.deprecate_patch("short_name_of_the_change")` and the new code. Histories with the patch still replay (tried). **For S10:** from then on `check_history_files.py` refuses these histories, because it looks for the name in a `workflow.patched("…")`; so that check changes together with OD-12.
3. **Later remove `deprecate_patch` too,** when no workflow is open that ran with `patched`. If it goes too early, those workflows stop with `NondeterminismError` (tried).

## 5. A wrong version is running

**How it looks:** a goal does not move although both workers run, and the last line of `tctl workflow show -w <ID>` stays `WorkflowTaskFailed` (the code does not fit) or `WorkflowTaskScheduled` (no worker takes the work). The monitor reports `workflow_task_failing` when the code fails again and again (from the third attempt on), and `workflow_not_running` when no worker has taken the work for more than five minutes (`MONITOR_FINDINGS.md`, section 3). Goals and events are safe.

**Do this first: go forward.**

1. Stop the workers: Ctrl-C in the terminal of `make worker`.
2. Correct the code. The replay test must pass.
3. Start again: `make worker`. The stuck workflows go on by themselves. In our trial this took less than 15 seconds.

## 6. Going back

Going back to older code is the last choice. Take the first row that fits.

| What is wrong | Steps |
|---|---|
| **You want everything to stand still** | 1. Ctrl-C in the terminal of `make worker`. That is all. The API goes on, and goals and events wait in PostgreSQL. 2. `make worker` starts again where it stopped |
| **The workers** | Section 5 first. If the code cannot be corrected, see "Workers: last resort" below |
| **The relay** | **Never run the S02 relay on a database with migration 0004.** It does not know the new events and would block them for good. It cannot start by accident: it stops with exit 3 and `role differs from the catalog` (tried with the relay of commit `86fc247`). Do not work around this. Correct the present relay instead |
| **Migration 0004** | See "Migration 0004" below. Normally the answer is: it stays |

### Workers: last resort

Old code must not meet a history that newer code has written. So the open workflows are ended, and the monitor starts them again from PostgreSQL. No step is done twice, because each step has its key in the database.

1. Stop everything: Ctrl-C in the terminal of `make worker`.
2. Get the older worker code (UNVERIFIED: tried only with the present code). It must still fit migration 0004, so it can never be code from S02.
3. End all open goal workflows, and see that none is left. Temporal needs a few seconds for this:
   ```bash
   tctl workflow terminate --query "ExecutionStatus = 'Running' AND WorkflowType = 'GoalWorkflow'" --reason rollback --yes
   tctl workflow list --query "ExecutionStatus = 'Running'"
   ```
4. Start again: `make worker`. The monitor starts the workflow of every open goal that is older than 5 minutes; a younger one follows when it is 5 minutes old, or with its next event.
5. **Wait until the youngest open goal is 5 minutes old.** Before that, `monitor_once` can end with exit 0 although no workflow runs, because it does not look at younger goals. Then ask `monitor_once` until it ends with exit 0, and see that the workflows are there again:
   ```bash
   monitor_once; echo "exit $?"
   tctl workflow list --query "ExecutionStatus = 'Running'"
   ```

### Migration 0004

If the database is already at 0005 (S04), first go back to 0004 as in `docs/runbooks/S04_LOCAL_UPGRADE.md`, "Going back".

Migration 0004 can be taken back only while no S03 work is in the database. If one step was done or one new kind of event was written, the command refuses and changes nothing. **Do not delete rows to make it work.** Then 0004 stays, and you go forward.

1. Stop everything: the API, and Ctrl-C in the terminal of `make worker`.
2. Run:
   ```bash
   infra/local/run-with-env.sh --stack local check-folder && infra/local/run-with-env.sh --stack local --db dev --dsns migration .venv/bin/revenueos-migrate downgrade 0003
   infra/local/run-with-env.sh --stack local --db dev --dsns migration .venv/bin/revenueos-migrate current
   ```
3. The role `revenueos_monitor` stays, and so does the closed right to write large objects. Neither harms S02.
