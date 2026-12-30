# Runbook: bring your own local database from S02 to S03

> **Note of 2026-12-30:** this page is only for a copy of the code that ends at S03. If `ls infra/local/s04-operator.sh` finds the file, your copy has S04. Then do not use this page: use [`S04_LOCAL_UPGRADE.md`](S04_LOCAL_UPGRADE.md), also if you have never done the upgrade to S03. With the code of S04, step 6 below stops, and the programs of step 9 do not start on a database at `0004`.

**Only for after the owner's approval of the S03 pull request.** Until then, do nothing on this page. Your database keeps working as in S02 (`docs/decisions/S03-ratified.md`, section 2).

**For:** the owner, on the computer where the local stack runs. You do this once. Your companies, goals and events stay.

**How to use this page**

- Do one step at a time, from top to bottom. Go on only when you see what the step says you should see.
- Type every command in a terminal that is open in the folder of the repository.
- The `make` commands print many lines that look like program code. That is normal. Only the last lines matter.
- If a step stops with a message, go to "If a step refuses" below. Do not try to get around it.
- You can stop after any step and go on later. Doing a step twice does no harm. Do not start other programs of this project in between.

**UNVERIFIED** marks what could not be tried without your approval or your computer. Everything else was tried on 2026-12-26 on a throwaway copy of an S02 stack with four goals in it.

## Step 1: get the approved code

Stop everything of this project that is still running in a terminal, for example `make api`: press Ctrl-C there. Then:

```bash
git switch main
git pull
ls infra/local/s03-operator.sh
```

(UNVERIFIED: it needs the merged pull request.)

**You should see** as the last line: `infra/local/s03-operator.sh`

If it says `No such file or directory`, the S03 pull request is not merged yet. Stop here.

## Step 2: install the programs of S03

```bash
make bootstrap
```

**You should see** near the end: `bootstrap: Python done.` It may download packages first.

## Step 3: start the database

```bash
make up
```

**You should see** a line with `revenueos-local-postgres-1` and `(healthy)`.

## Step 4: add the password for the new role

```bash
make rotate-local-passwords
```

This adds a random password for the new role `revenueos_monitor` to your file `infra/local/.env`. It also replaces old example passwords, if you still have any. It never shows a password.

**You should see** as the last line: `rotate-local-passwords: PASS`

The words `monitor role absent (not provisioned), skipped` are right here. The role comes in step 5.

## Step 5: say that you have approved, and create the role

With this command **you** confirm that you have approved the S03 pull request. No program does it for you. Copy the whole line:

```bash
REVENUEOS_S03_MONITOR_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s03-operator infra/local/s03-operator.sh before-migration
```

(UNVERIFIED with the first word: only you may say it. The rest of the line was tried on the throwaway copy.)

It creates the role `revenueos_monitor` for both databases, `revenueos` and `revenueos_test`. The role can read IDs, states and times of all tenants, but no content, and it cannot write. The step also closes the right to write large objects, which nobody here needs.

The first word counts for this one command only. Do not put it into `infra/local/.env`: it is not read from there.

**You should see:**

```text
s03-operator: before-migration done: revenueos_monitor exists (no table privilege given); next: migrate
```

## Step 6: change the database

```bash
make migrate
```

**You should see** these two as the last lines:

```text
0004 (head)
s02-operator: step B done: revenueos_purge may delete expired goal_requests rows in database revenueos
```

## Step 7: check the result

```bash
infra/local/run-with-env.sh --stack local --db dev --dsns s03-operator infra/local/s03-operator.sh after-migration
```

This only compares all roles and rights with the reviewed list. It changes nothing.

**You should see:**

```text
s03-operator: after-migration done: roles, privileges and policies of database revenueos equal the reviewed catalog
```

## Step 8: the same for the test database

First:

```bash
make migrate DB=test
```

**You should see** the same as in step 6, but with `database revenueos_test` at the end. Then:

```bash
infra/local/run-with-env.sh --stack local --db test --dsns s03-operator infra/local/s03-operator.sh after-migration
```

**You should see** the same as in step 7, but with `database revenueos_test`.

## Step 9: start S03 for the first time

```bash
make up PROFILE=workflow
```

**You should see** two lines with `(healthy)`: `revenueos-local-postgres-1` and `revenueos-local-temporal-1`. Then:

```bash
make worker
```

**You should see** lines with `relay started`, `monitor started` and two times `worker connected`. The command keeps the terminal busy. That is right.

**Do not be alarmed by this:** for each open goal that S02 has already delivered, the monitor prints one line with `"level":"ERROR"`, `"finding":"missing_workflow"` and `"outcome":"started"`. S02 had no workflows, so the monitor starts the missing ones. About a minute later comes a line with `round finished` and `"count":0`. It means that nothing is left to repair.

To stop, press Ctrl-C once. **You should see** `make worker: stopped`.

You are done. For every other day, see `infra/local/README.md`, "Every day: Temporal and the workers".

## If a step refuses

Read the last lines. If one of them is in the table, do what it says. Then repeat the **same** step.

| Step | You see | What to do |
|---|---|---|
| 2 to 9 | `prerequisite missing: …` | Install or start what the line names. For Docker: open Docker Desktop and wait until it runs |
| 3 to 9 | A line about the Docker daemon, for example `Cannot connect` or `failed to connect` | Docker is not running. Open Docker Desktop, wait until it runs, then repeat |
| 4, 6, 8, 9 | `PostgreSQL (local stack) is not running` | Do step 3 again |
| 5, 7, 8 | `no single running postgres container`, or `service "postgres" is not running` | Do step 3 again |
| 5 | `REVENUEOS_MONITOR_PASSWORD is not set` | Do step 4 first |
| 5 | `refused: revenueos-local is the owner's own database` | The first word of the command is missing. If you have approved the pull request, copy the whole line again |
| 5 | `refused: the role revenueos_monitor exists, but it has …`, or `already holds privileges` | Somebody has changed the role. **Stop and ask for help.** Send the message along. Do not delete anything |
| 6, 8 | `STOPPED, nothing was changed`, and it names the role `revenueos_monitor` | Do step 5 first |
| 6, 8 | `migrate_refused:…` | The migration was not made. **Stop and ask for help.** Send the last lines along |
| 7, 8 | `missing policy`, and at the end `differs from the reviewed catalog` | Step 6 is missing (for the test database: the first command of step 8). Do it, then check again. If the message stays, stop and ask for help |
| 7, 8 | Other lines, and at the end `differs from the reviewed catalog` | **Stop and ask for help.** Send the lines along, and do not go on to step 9 |
| 9 | `Temporal (local stack) is not running` | The first command of step 9 is missing |
| 9 | `make worker: FAILED` | One of the four programs has ended. Its last line above says why. Send it along if you ask for help |

If the message is not in the table: do step 3 and then the same step once more. If it stops again, stop there and ask for help with the last ten lines. None of these messages shows a password. The file `infra/local/.env` holds your passwords: never send it to anyone.

If your database is ever deleted and made again, do all steps from step 3 on again.

Going back to S02 is described in `WORKFLOW_VERSIONING.md`, section 6. Normally the answer is: you go forward.
