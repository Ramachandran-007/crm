# Runbook: bring your own local database to S04

**Only for after the owner's approval of the S04 pull request on GitHub.** Until then, do nothing on this page (`docs/decisions/S04-ratified.md`, section 2).

**For:** the owner, on the computer where the local stack runs. You do this once. Your companies, goals and events stay.

**It does not matter where you start:** S01, S02, S03, or an empty database. You do not need `S03_LOCAL_UPGRADE.md`.

There are four steps. Do them from top to bottom, in a terminal that is open in the folder of the repository. Go on only when you see what the step says you should see. If something else comes, go to "If it stops". Doing a step twice does no harm.

## Step 1: stop everything, and get the approved code

Press Ctrl-C in every terminal in which something of this project still runs, for example `make api` or `make worker`. Then copy these lines:

```bash
git switch main
git pull
make bootstrap
make up
```

**You should see** a line that begins with `bootstrap: Python done.`, and then a line with `revenueos-local-postgres-1` and `(healthy)`.

## Step 2: look where you are

```bash
make upgrade-status
```

This changes nothing. **You should see** two lines like these, for your normal database and for the one that the tests use:

```text
  Your database:       S02 (revision 0003)
  Your test database:  S02 (revision 0003)
```

It can also say `S01`, `S03` or `empty`, and the two lines can differ. All of that is fine.

- If the last line but one says `An upgrade to S04 is needed`, go on with step 3. The very last line is then `make: *** […] Error 3`. That is right here. It only means "needed".
- If it says `Nothing to do: both are at S04.`, go on with step 4.
- If it says `No rule to make target`, the S04 pull request is not merged yet. Stop here.

## Step 3: give your approval, and upgrade

This step creates two new database logins. Each of them needs **your own** approval, and no program gives it for you:

| Login | What it can do | You approved it with | The word |
|---|---|---|---|
| `revenueos_monitor` | Read the IDs, states and times of all companies. No goal text | The S03 pull request | `REVENUEOS_S03_MONITOR_APPROVED=yes` |
| `revenueos_agent` | Read the text of a goal while a question to the model about it is open, and write down the answer | The S04 pull request | `REVENUEOS_S04_AGENT_APPROVED=yes` |

Have you approved both pull requests on GitHub? Then put both words in front of the command, in one line:

```bash
REVENUEOS_S03_MONITOR_APPROVED=yes REVENUEOS_S04_AGENT_APPROVED=yes make upgrade-local
```

If you have not approved one of them, stop here. The command also stops if a word that it needs is missing, and it changes nothing then.

**The words count for this one command only.** Never use `export` for them, and never write them into `infra/local/.env` or into a file that your terminal reads at the start.

It takes less than a minute. Before each part it says what it changes. It adds random passwords for the new logins to `infra/local/.env` and never shows them. It never changes a password that is there. Before it changes a database, it saves a copy of it.

**You should see** `ok` under each line, and as the last line:

```text
upgrade-local: DONE. Both databases are at S04. What was in them is still there.
```

## Step 4: start S04

```bash
make up PROFILE=workflow
make worker
```

**You should see** lines with `relay started`, `monitor started` and three times `worker connected`. The command keeps the terminal busy. That is right. To stop, press Ctrl-C once. **You should see** `make worker: stopped`.

**What happens to your open goals:** they are planned by the mock model, and their tasks are done. Then they are `running`. A new goal, or one that nothing had worked on yet, takes a few seconds. **A goal that was already `planning` with S03 can take up to one hour,** because S03 looks at a goal once an hour. Leave `make worker` running until then. Goals that are closed, or paused by you, do not change. Nothing is sent to anyone, no AI provider is asked, and no real money is spent.

**Do not be alarmed by this:** the monitor may print a line with `"level":"ERROR"`, `"finding":"missing_workflow"` and `"outcome":"started"` for an older open goal. It means that the monitor has started what was missing. About a minute later comes `round finished` with `"count":0`: nothing is left to repair.

You are done. For every other day, see `infra/local/README.md`, "Every day: Temporal and the workers".

## The step for the advisory locks

**Only for after the owner's approval of the pull request of SR-153.** It is a small step after S04. An advisory lock is a sign "please wait" in the database. A suspension uses it, so that it waits only for the tasks that are already running. From this step on, only two logins may put up such a sign: the one of the API and the workers, and the one that owns the database. Without it, any other program that somebody took over could block a company for good. Your rows do not change.

Do step 1 of this page first: stop everything, and get the approved code. Then:

```bash
REVENUEOS_SR153_RIGHTS_APPROVED=yes make upgrade-local
```

**You should see** `ok` under each line, and `upgrade-local: DONE.` as the last line. Then `make worker` as in step 4. The word counts for this one command only, like the two in step 3. If you do steps 1 to 3 for the first time with this code, put all three words in front of the one command.

**If you forget it, nothing breaks half way.** `make upgrade-status` says `The step for the advisory locks (SR-153) is missing.` `make worker` and `make migrate` say `STOPPED` and change nothing. Your data stays as it is.

## If it stops

Read the last lines. If one of them is in the table, do what it says. Then repeat the **same** step. It goes on where it stopped.

| You see | What to do |
|---|---|
| `prerequisite missing: …` | Install or start what the line names |
| A line about the Docker daemon, for example `Cannot connect` | Open Docker Desktop, wait until it runs, then repeat |
| `refused, nothing was changed: the stack revenueos-local belongs to the folder …` | You have a second copy of this repository, and the database was started from there. Do this page in that folder |
| `the database did not answer` | `make up`, then repeat |
| `a program of this project is still running` | Press Ctrl-C in every terminal with `make api` or `make worker`, then repeat |
| `the owner has not said yet that the pull request of … is approved` | A word is missing in step 3. Look at the table there: have you approved that pull request? |
| `has a public example password for a new role` | `make rotate-local-passwords`, then repeat |
| `this revision is newer than this copy of the code` | `git pull`, then `make bootstrap`, then repeat |
| `upgrade-local: FAILED` | The lines above it say where your two databases are now. Do step 3 once more. If it fails again at the same place, **stop and ask for help.** Send the last twenty lines along. Do not delete anything. Your data is still there |
| `the rights to advisory locks in this database are not the reviewed ones` | "The step for the advisory locks" above |
| `make worker: STOPPED, nothing was started: the database login revenueos_agent does not work yet` | Step 3 is missing |
| `startup_refused:config:` and a name such as `ANTHROPIC_API_KEY` | Your terminal has a setting of an AI provider. See `infra/local/README.md`, "S04: a terminal with the key of an AI provider" |
| `make worker: FAILED` | One of the five programs has ended. Its last line above says why. Send it along if you ask for help |

None of these messages shows a password. The file `infra/local/.env` holds your passwords, and the copies in `infra/local/.state/` hold your data: never send either to anyone.

If your database is ever deleted and made again, do steps 1 to 4 again.

---

## For a helper: what the command does

`make upgrade-local` is `infra/local/upgrade-local.sh`. Its log is `build/upgrade-local/log.txt` (mode 600, without passwords). It keeps this order, and so must every other way:

| Order | What | Why in this place |
|---|---|---|
| 1 | Stop the workers and the relay | An S03 relay does not know the new events of S04 and would quarantine them for good |
| 2 | `before-migration` of `s02-`, `s03-` and `s04-operator.sh` | A migration gives rights to roles. It refuses if one is missing |
| 2b | `s04-operator.sh lock-rights` | Sets the rights to advisory locks in both databases (SR-153). Without them no worker starts |
| 3 | `make migrate` | |
| 4 | `after-migration` of the same three | Compares the rights with the reviewed list before a program uses them |
| 5 | Start the API and the relay | They must understand the new events and states before a worker writes the first one |
| 6 | Start the three workers and the monitor | The agent worker is new. Without it every goal waits at its first question, so `make worker` starts all five programs or none |

**There is no stop in the middle.** With the code of S04, `make migrate` stops until both roles exist, and the relay, the monitor and the activity worker refuse to start on a database at 0004.

### The same with single commands

Use this if the command must not be used. The lines with a word are only for the owner, with the same rule as in step 3. Leave out the line for `s03-operator.sh before-migration` if `make upgrade-status` says `S03` for one of the databases.

```bash
make rotate-local-passwords
REVENUEOS_S03_MONITOR_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s03-operator infra/local/s03-operator.sh before-migration
REVENUEOS_S04_AGENT_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s04-operator infra/local/s04-operator.sh before-migration
REVENUEOS_SR153_RIGHTS_APPROVED=yes infra/local/run-with-env.sh --stack local --dsns s04-operator infra/local/s04-operator.sh lock-rights
```

Each operator line ends with `before-migration done` or `lock-rights done`. Then the normal database:

```bash
make migrate
infra/local/run-with-env.sh --stack local --db dev --dsns s03-operator infra/local/s03-operator.sh after-migration
infra/local/run-with-env.sh --stack local --db dev --dsns s04-operator infra/local/s04-operator.sh after-migration
```

Then the test database:

```bash
make migrate DB=test
infra/local/run-with-env.sh --stack local --db test --dsns s03-operator infra/local/s03-operator.sh after-migration
infra/local/run-with-env.sh --stack local --db test --dsns s04-operator infra/local/s04-operator.sh after-migration
make upgrade-status
```

The last command says `Nothing to do: both are at S04.` This way makes no copy of the databases.

### Going back

Normally the answer is: you go forward. If something is wrong, press Ctrl-C in the terminal of `make worker`. Then nothing is worked on, and nothing is lost until it is repaired.

- The migration can be taken back only while no S04 work is in the database. Otherwise this refuses and changes nothing. **Do not delete rows to make it work.**
  ```bash
  infra/local/run-with-env.sh --stack local check-folder && infra/local/run-with-env.sh --stack local --db dev --dsns migration .venv/bin/revenueos-migrate downgrade 0004
  ```
- The copy from before the upgrade can be put back. That is the owner's decision. The next part says how.

#### Put an old copy back

> **Read this first. An old copy does not only take new things away. It also brings old things back, and no program tells you so.**
>
> | After it, this is back or gone | What to do |
> |---|---|
> | Goals and events that were made after the copy are not in your database any more | They are still in the database from before, which the command keeps. No program brings single ones over. Write down which ones you still need |
> | A goal that you paused or cancelled after the copy is running again | Pause or cancel it again **before** `make worker` |
> | A company that you suspended after the copy is active again | Suspend it again **before** `make worker` |
> | Something that was deleted after the copy is there again | Delete it again. With invented data there is no harm. **With real people's data this would not be allowed** |
> | Money already spent after the copy is no longer counted, so the limits of the day and the month allow it once more | Today only the mock is asked, so nothing real is spent. **With a real AI provider: do not start the workers. Ask first** |
> | Rights in the database are those of the old day | `make upgrade-status`, then step 3 again. Do not start anything before it says `Nothing to do` |
> | Temporal does **not** go back. It still knows steps that the database has forgotten | Do not start `make worker`. Ask first |
>
> **From S07 on this way is closed:** a message could be sent a second time, and somebody who no longer wants mail could get some. Then only the restore procedure of S10 counts.

1. Press Ctrl-C in every terminal with `make api` or `make worker`.
2. See which copies there are. `before-s04-…` is from before the upgrade, `dev` is your normal database, and `test` is the one of the tests:
   ```bash
   ls infra/local/.state/
   ```
   **Use only a copy that `make upgrade-local` or this command made on this computer.** The database runs what is in the file with all rights, before anything is compared, so a file from somewhere else could do harm.
3. Put one back, with its exact name from that list:
   ```bash
   make put-back COPY=infra/local/.state/before-s04-dev-….dump
   ```

**You should see** `ok` under each line, and then `put-back: DONE.` It takes less than a minute with a small database.

**The command does not delete your present database.** It saves it to a file, loads the old copy into a new database beside it, and compares the two. Only if the new one holds exactly what the copy holds, it swaps the names. The database from before stays, with `_old_` and the time in its name. If anything is wrong, it stops, and your database is as it was:

| You see | What to do |
|---|---|
| `the copy cannot be read` | The file is cut off or broken. Take another copy |
| `the role "…" does not exist in this database server` | This is a new computer. Do steps 1 to 4 of this page first, then repeat |
| `a program is still connected` | Press Ctrl-C in every terminal with `make api` or `make worker`. Close every other program that looks into the database. Then repeat |
| `too little space` | Make room on the disk, then repeat |
| `is not the same as the copy`, `has no row rules in force`, or something else | **Stop and ask for help.** Your present database is as it was |

**If you press Ctrl-C:** wait for the next line. It says `the present database is still in place` or `the copy is in place, the old one is kept as …`, and what to do then.

**If you change your mind:** the last lines name the file with the state from before, `infra/local/.state/before-put-back-….dump`. The same command puts that one back.

Then do step 3 of this page again. If it says that a word is missing, the old copy does not know that login or that right yet, and your word is needed once more. The old workflows in Temporal do not go back, so **ask before you start `make worker`.** Whether the code of an older stage runs beside the newer logins has not been tried.

#### Copies: how long to keep them

Before each upgrade, and before a copy is put back, the command saves a copy of your database in `infra/local/.state/`. **Such a file holds everything: all companies, all goal texts, also what you delete later.** It is readable only for you, and nothing deletes it by itself. The same holds for a database with `_old_` in its name.

- Keep them until the new version has worked for you for a while, **at most 30 days.** (Proposal; a real period for real people's data is a lawyer's question.)
- Never send a copy to anyone, and do not put it into a cloud folder.
- **See what is there.** The first command shows the names of the files that are older than 30 days, the second one all databases. Both change nothing:
  ```bash
  find infra/local/.state -maxdepth 1 -name 'before-*.dump' -mtime +30
  infra/local/run-with-env.sh --stack local compose exec -T postgres bash -c 'psql --username "$POSTGRES_USER" --list'
  ```
- **Only you delete them,** one by one, with the exact name from that list. After that it cannot be put back any more. No program and no agent does it for you. For a file: `rm infra/local/.state/before-s04-dev-….dump`. For a database, only one with `_old_` in its name; it asks once more, and you answer `y`:
  ```bash
  infra/local/run-with-env.sh --stack local compose exec postgres bash -c 'dropdb --username "$POSTGRES_USER" --interactive "$1"' _ revenueos_old_…
  ```
