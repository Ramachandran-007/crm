# infra/local — Revenue OS local development stack

**Profile:** `local` only (see `docs/architecture/DEPLOYMENT_PROFILES.md`).
**Data allowed:** synthetic only. No customer data, no real credentials, no real providers.
**Owner:** SRE/Platform agent (S00). Consumed by S01 tickets ROS-001 (Makefile/CI) and ROS-008 (restart/rollback tests).

This directory is a **local bootstrap**, not infrastructure-as-code for any cloud environment. Nothing here
provisions cloud resources, and nothing here may be pointed at staging, pilot or production.

## Contents

| File | Purpose |
|---|---|
| `docker-compose.yml` | PostgreSQL 17 (always on); Temporal dev server (profile `workflow`, or `workflow-ui` with its web page). Images pinned by tag **and digest** |
| `docker-compose.gate.yml` | Gate/CI override: project `revenueos-gate`, tmpfs data (blank every run), port 25433, connection logging (H-SEC-10) |
| `test-ports.sh` | The fixed ports of the test stacks (gate, failure injection), in one place and below the ports that the system gives to outgoing connections (SR-131). `make scan-source` checks them |
| `free_test_port.py` | A free random port for a throwaway stack or process, from the block in `test-ports.sh`. The scripts and the tests all use this one |
| `.env.example` | `example-*` placeholder values only. Copy to `.env` (git-ignored via `infra/local/.gitignore`) |
| `db/init/10-roles-and-databases.sh` | One-time bootstrap on an empty volume: owner role, app role, `revenueos` + `revenueos_test` DBs |
| `run-with-env.sh` | Runs one command with the stack's environment; derives the role-named DB URLs and exports only those requested (`--dsns`) |
| `s02-operator.sh` | Operator steps for the S02 roles: `before-migration` (step A), `after-migration` (step B), `check-events` (held events of every tenant), see [S02 roles](#s02-roles-operator-steps) |
| `s03-operator.sh` | Operator steps for the S03 role: `before-migration` and `after-migration`, see [S03](#s03-monitor-role-temporal-and-the-workers) |
| `upgrade-local.sh` | `make upgrade-status` and `make upgrade-local`: bring your own databases to S04, see [the guide](../../docs/runbooks/S04_LOCAL_UPGRADE.md) |
| `put-back.sh` | `make put-back COPY=…`: put a saved copy of one of your own databases back; the present one stays under another name, see [the guide](../../docs/runbooks/S04_LOCAL_UPGRADE.md#put-an-old-copy-back) |
| `local-databases.sh` | What `upgrade-local.sh` and `put-back.sh` share: the names of the stages, and the copy of a database |
| `s04-operator.sh` | Operator steps for the S04 role: `before-migration` and `after-migration`, and `lock-rights` for the advisory locks, see [S04](#s04-agent-role) |
| `gate-a07.sh` | The A-07 gate harness (`make gate-a07`; run order in `docs/architecture/A07_RLS_DESIGN.md` §8.2) |
| `audit_pg_connections.py` | S01-SEC-19 superuser-use audit of a gate/CI connection log (with `--self-test`); SR-12 operator-session counts and windows |
| `rotate-local-passwords.sh` (+ `rotate_local_passwords.py`) | `make rotate-local-passwords`: replace stale local role passwords in `.env` and apply them to the running local cluster (Q-83 (ADR 1)) |
| `rotation_selftest.py` | `make test-rotation` (SR-22): the rotation tool's automated test, on a throwaway tmpfs project and an env file generated from `.env.example` only |
| `gate_preload.py` | Gate step: one accepted `POST /v1/goals` per tenant through the real API (non-vacuity rows) |
| `demo-s01.sh` (+ `demo_s01.py`) | `make demo` (ROS-009): the S01 demonstration on the gate stack, see [Demo](#demo-make-demo-ros-009) |
| `demo-s02.sh` | `make demo-s02`: the S02 demonstration on its own throwaway stack, see [S02 demo](#s02-demo-make-demo-s02) |
| `demo-s03.sh` | `make demo-s03`: the S03 demonstration on its own throwaway stack, see [S03 demo](#s03-demo-make-demo-s03) |
| `demo-s04.sh` | `make demo-s04`: the S04 demonstration on its own throwaway stack, see [S04 demo](#s04-demo-make-demo-s04) |

| Service | Image (exact tag) | Host address | Profile | First needed |
|---|---|---|---|---|
| `postgres` | `mirror.gcr.io/library/postgres:17.12-bookworm@sha256:1eff563f…` | `127.0.0.1:55432` (gate: 25433) | (default) | S01 |
| `temporal` | `mirror.gcr.io/temporalio/temporal:1.10.2@sha256:ab03d4a3…` (`server start-dev`, SQLite) | `127.0.0.1:57233` | `workflow` (no web page) | S03 |
| `temporal-ui` | the same image and the same data | `127.0.0.1:57233`, web page `http://127.0.0.1:58233` | `workflow-ui` | S03, only if you want to look. Not together with `temporal` |

Non-standard host ports (55432, 57233, …) avoid colliding with services already running on a developer machine.
The three ports of the local stack (55432, 57233, 58233) lie where Linux also takes ports for outgoing connections (32768 to
60999). If `make up` once says "address already in use" although nothing runs there, start it again.
The test stacks no longer have this problem. An older `.env` that still names the old gate port
needs no change: the scripts read that old default as 25433.

## Prerequisites (blueprint §15.4)

Git, Python 3.12+, `uv`, Node.js current LTS, `pnpm` (or the package manager ROS-001 pins), Docker Engine or
Docker Desktop with the Compose v2 plugin, an editor. Check with:

```bash
git --version; python --version; uv --version; node --version; pnpm --version
docker --version; docker compose version
```

Only Docker + Compose are needed for this directory. No model API key, no cloud credentials, no AWS CLI.

## Start / stop

All commands run from the repository root. Prefer the Makefile (`make up`, `make down`, `make migrate`, `make seed`,
`make inspector`, `make test`, `make gate-a07`; `make help`). The raw Compose equivalents:

```bash
cp infra/local/.env.example infra/local/.env       # once; edit values if you like (they stay local)

# Start PostgreSQL only (everything S01 needs)
docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env up -d postgres
docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env ps        # wait for "(healthy)"
docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env exec postgres \
  pg_isready -h 127.0.0.1 -p 5432 -d revenueos

# Temporal (needed from S03 on; `make up PROFILE=workflow` starts both)
docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env --profile workflow up -d temporal

# Stop. Containers are removed; named volumes (your data) are KEPT.
docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env --profile workflow --profile workflow-ui down
```

If no env file is supplied (and `infra/local/.env` does not exist), Compose **fails closed**: every credential
uses `${VAR:?}` and the command errors instead of starting with blank or default passwords.

**Two copies of this repository on one computer share one local stack**, because the project name and the data volume are the same. Every command of this repository that would change that stack or its data refuses if the stack was started from another folder, and it names the folder. Commands that only read (`ps`, `logs`, `make check-events`) still work. To take the stack over on purpose, for that one command: `REVENUEOS_REPLACE_STACK_OF=<the exact folder that the refusal names> make up`. **It does not stop everything:** a `docker compose` command that you type yourself, as above, or a database program that you start by hand still reaches the first copy's stack.

## Demo (`make demo`, ROS-009)

One command shows the S01 exit criteria through the real API, with synthetic tenants only:

```bash
cp infra/local/.env.example infra/local/.env   # once
make bootstrap                                 # once
make demo                                      # about 15 seconds; the first run also downloads the PostgreSQL image
```

Needs Docker with Compose 2.24.4 or newer (needed for `!override`; not tested on older versions), `make`, `python3`
3.10 or newer (tested with 3.10.20 and 3.13) and `uv` exactly 0.11.32. `make bootstrap` installs the project's own
Python 3.13 in `.venv`. The API, the migrations, the tests, the connection-log audit and the A-07 preload run with it;
the pin check, the secret scan and small helper commands in the scripts use the system `python3`.

It uses the **gate stack** (project `revenueos-gate`, port 25433, data on tmpfs), so it starts from a blank database
every time and never touches the local stack or its volume. Each check prints what was done, the expected result and
the actual result. The last line is `DEMO RESULT: PASS` (exit 0) or `DEMO RESULT: FAIL` (exit 1); a missing
prerequisite is exit 2 with a one-line reason.

| Step | Shown | Expected |
|---|---|---|
| 1 | `POST /v1/goals` as tenant A on a blank database | `202`; rows 0/0/0 before, 1/1/1 after (goals / goal_requests / outbox_events) |
| 2 | The same request with the same `Idempotency-Key` | `202`, same `goal_id` and `event_id`; rows still 1/1/1 |
| 3 | The same key with a changed body | `409 idempotency_key_conflict`; rows still 1/1/1 |
| 4 | Tenant B reads tenant A's goal | `404 not_found`, the same answer as for an id that does not exist |
| 5 | A forced error leaves no half-commit | **Not shown here; shown by `make gate-fi`.** The test-only fault hook needs a second API process started with a fault setting, and failure injection runs on the throwaway stack only |
| 6 | The API process is stopped and a new one started | `GET` returns the same goal; the replay returns `202` with the same ids |
| 7 | The PostgreSQL rows, read with the read-only inspector role | 1 row per table, all tenant A; the rows match the API answers |

Step 6 restarts the **API process** only. A restart of PostgreSQL itself is covered by `make gate-fi` (throwaway
stack with a persistent volume); the gate stack keeps its data in memory. After step 7 the script audits the
connection log (no superuser session over TCP, S01-SEC-19), stops the API and removes the gate stack, also after a
failure. Details of the run are in `build/demo-s01/` (git-ignored); no token, password or database URL is printed
or written there by the demo.

* `KEEP=1 make demo` leaves the gate PostgreSQL running and prints the command that shows the rows again. Stop it
  with `make gate-down`.
* The demo refuses to start (exit 2) while the gate stack exists (another gate or demo run, or one left up by
  `make gate-s01` or `KEEP=1`): run `make gate-down` first. It never discards a database it did not start.
* `REVENUEOS_DEMO_SELFTEST_FAIL=1 make demo` is the demo's own self-test: check 4.2 then expects a wrong status on
  purpose, and the run must end with `DEMO RESULT: FAIL` and exit 1.

## S02 demo (`make demo-s02`)

Shows what S02 added: pausing and cancelling a goal, the list of events, the audit records, and the delivery of
events, also after a crash. A paused goal is resumed, and a cancelled one is not. All companies and goals in it are made up. Nothing is sent to anyone.

**What it needs.** Docker must be running, and the project must be set up once. You do not need an `.env` file.

```bash
make bootstrap    # once
make demo-s02     # about 20 seconds before S03, not measured since; the first run also downloads two images
```

**What it touches.** It starts its own temporary database and its own temporary Temporal (project `revenueos-demo-s02`),
uses them only for this run, and removes them at the end. The events are delivered to that Temporal. No worker runs, so
nobody works on the goals. Your local database and your local Temporal are not touched and can keep running.

**How to read it.** Each check shows what was done, what was expected and what happened. The last line is the result:

| Last line | Meaning |
|---|---|
| `DEMO RESULT: PASS` | Every check gave the expected result |
| `DEMO RESULT: FAIL` | Something was different, or the demo was stopped. The lines marked `FAIL` or `FAILED` say what; details are in `build/demo-s02/` |
| `demo: prerequisite missing: …` | The demo did not start. The line says what is missing. If Docker does not answer, the lines below it say what to do and how to see Docker's own message |

**To stop it early,** press Ctrl-C once and wait a few seconds. It cleans up and ends with
`DEMO RESULT: FAIL (interrupted before the end)`. That is normal.

**If the program was killed,** it still cleans up by itself. That takes a few seconds and ends with
`DEMO RESULT: FAIL (killed before the end)`.

**If everything stopped at once** (power cut, computer restarted), just run `make demo-s02` again. It removes what the
earlier run left, says so, and then starts. It does this only if it can prove that the earlier run was its own: started
from this folder, with the port that run noted down. Otherwise it leaves everything alone and refuses to start.
Then run these two commands:

```bash
docker compose -p revenueos-demo-s02 down    # removes only what has the name of this demo
make demo-s02
```

If it says that another `make demo-s02` is running, wait a minute and try again.

## S03 demo (`make demo-s03`)

Shows what S03 added: goals are worked on by themselves, also after a crash, an outage of the workflow service and a pause,
a passed deadline ends a goal, and the monitor finds nothing wrong. All companies and goals in it are made up. Nothing is sent to anyone.

```bash
make bootstrap    # once
make demo-s03     # 2 to 4 minutes
```

It starts its own throwaway database and Temporal (project `revenueos-demo-s03`) and removes them at the end. It needs
Docker, but no `.env` file and no approval for your own stack, which it does not touch. The last line is
`DEMO RESULT: PASS` or `DEMO RESULT: FAIL`; details are in `build/demo-s03/`. Reading it, stopping it and starting again
after a power cut work as described for the S02 demo above.

## S04 demo (`make demo-s04`)

Shows what S04 added: a goal is planned by a model, its tasks use only the tools that are allowed, a text that gives orders to the
model gets nothing done, and the work stops when the money for the day is used up. The costs are shown in rupees and paise. The
model is a mock: no AI provider is asked, and no real money is spent. All companies and goals in it are made up.

```bash
make bootstrap    # once
make demo-s04     # 1 to 2 minutes
```

It starts its own throwaway database and Temporal (project `revenueos-demo-s04`) and removes them at the end. It needs
Docker, but no `.env` file and no approval for your own stack, which it does not touch. The last line is
`DEMO RESULT: PASS` or `DEMO RESULT: FAIL`; details are in `build/demo-s04/`. It does not start in the last 10 minutes before
midnight in India, because the money of the day is counted anew then.

## Connecting

| Who | Role | DSN variable in `.env.example` | Rights |
|---|---|---|---|
| `revenueos-migrate`, `revenueos-seed` | `revenueos_owner` | `REVENUEOS_MIGRATION_DATABASE_URL` | Owns DBs, `public` schema and every table it creates. NOSUPERUSER, NOBYPASSRLS, NOCREATEDB, NOCREATEROLE |
| API, workers, app-role tests | `revenueos_app` | `REVENUEOS_APP_DATABASE_URL` | CONNECT + schema USAGE; SELECT/INSERT/UPDATE on owner-created tables and sequences via default privileges. No CREATE, no TEMP, no DELETE/TRUNCATE by default, NOBYPASSRLS, not an owner |
| Relay process only (S02, D-26) | `revenueos_relay` | `REVENUEOS_RELAY_DATABASE_URL` | Unpublished rows of `outbox_events` only: SELECT on 15 columns, UPDATE on 9. No other table |
| Purge command only (S02, D-37) | `revenueos_purge` | `REVENUEOS_PURGE_DATABASE_URL` | DELETE of expired `goal_requests` rows. No SELECT |
| Monitor process only (S03, D-53) | `revenueos_monitor` | `REVENUEOS_MONITOR_DATABASE_URL` | SELECT on IDs, states and times of all tenants; no goal text, no writing |
| Agent worker process only (S04, D-61) | `revenueos_agent` | `REVENUEOS_AGENT_DATABASE_URL` | Only goals with an open model call: SELECT on the goal text and on what the call needs, writing the result of that call. No DELETE. Never together with another URL |
| QA inspection (D-06, test fixture) | `revenueos_qa_inspector` | `REVENUEOS_INSPECTOR_DATABASE_URL` | BYPASSRLS, read-only, `revenueos_test` only; created by `tests/fixtures/create_inspector_role.sh` (Q-61 (ADR-Q2)), never by a migration |
| Container entrypoint and Q-61 (ADR-Q2) step only | `revenueos_local_superuser` | — | Superuser, Unix socket inside the container only. Applications and tests must not connect as it |

Exactly seven DB URL variables exist, named by **role** (three from S01-ratified §8.2, relay and purge from
S02-ratified §5, monitor from S03-ratified §2, agent from S04-ratified §2). The environment selects the value
(`--db dev|test`, `--stack local|gate`), never the name: there are no `TEST_` variants.

**Why the app role must not own tables.** PostgreSQL skips RLS for a table's owner unless the table also has
`FORCE ROW LEVEL SECURITY`, and superusers or `BYPASSRLS` roles skip it entirely. If the app role is not an owner
and has neither attribute, the RLS policies added in ROS-004 (blueprint §9.2, ADR-010) actually constrain the
code path that serves requests.

**DELETE is not granted by default.** Audit and outbox tables must be append-only for the app role. A migration
that needs DELETE on a particular table grants it explicitly, so a reviewer sees it.

## S02 roles: operator steps

Migration 0003 needs the roles `revenueos_relay` and `revenueos_purge`. No migration creates a role, so an operator
runs `s02-operator.sh` as the superuser over the container's Unix socket (design: `S02_DB_RELAY_DESIGN.md` §1.5):

| Order | Command | What |
|---|---|---|
| 1 | `infra/local/run-with-env.sh --stack local --dsns s02-operator infra/local/s02-operator.sh before-migration` | Step A: create or correct both roles. Gives no right on any table |
| 2 | `make migrate` | 0003 refuses with `target_role_missing` if step 1 was skipped |
| 3 | the same as 1, with `after-migration` | Step B: `DELETE` on `goal_requests` for the purge role. Refuses unless both purge policies are exactly as reviewed and the purge role itself is safe (for example: no superuser, member of no role, and no role is a member of it) |
| any time | the same as 1, with `check-events` | Lists every quarantined event, and every event waiting longer than 1 hour. Exit 0: none. 3: findings. 1 or 2: the check did not run |

Steps 1 and 3 are safe to repeat. Step 3 is needed again after each downgrade and new upgrade, and for each database
(`--db dev` or `--db test`). Run the inspector script again after 0003.

The two passwords are `REVENUEOS_RELAY_PASSWORD` and `REVENUEOS_PURGE_PASSWORD`. In the local stack they come from
`.env`; `make rotate-local-passwords` adds them to an older `.env`. The gate stack generates them for each run if `.env`
does not have them.

## S03: monitor role, Temporal and the workers

S03 adds programs that work on goals: the relay, two Temporal workers and the monitor. S04 adds a third worker, the agent worker. They need Temporal and one more
database role, `revenueos_monitor`, which can read IDs, states and times of all tenants but no content.

### Once: the operator step and the migration

**Your own stack stops here on purpose until you approve.** The new role is allowed only after the owner has approved the
S03 pull request (`docs/decisions/S03-ratified.md`, section 2). Before that, `make migrate` prints `STOPPED, nothing was
changed`, and the operator step prints `refused`. Both are right: your database keeps working as in S02. No program sets
the approval for you.

After you have approved it, and with this copy of the code, follow [`docs/runbooks/S04_LOCAL_UPGRADE.md`](../../docs/runbooks/S04_LOCAL_UPGRADE.md): it does S03 and S04 together.

### Every day: Temporal and the workers

```bash
make up PROFILE=workflow    # PostgreSQL and Temporal
make worker                 # relay, the three workers and monitor, until Ctrl-C
```

- `make worker` keeps the terminal busy and shows the lines of all five programs. Use a second terminal for the rest.
- If one of the five ends by itself, `make worker` stops the others and says `FAILED`. The last line of that program says why.
- `make: Temporal (local stack) is not running` means that the first command is missing.
- `make worker: STOPPED, nothing was started: the database login revenueos_agent does not work yet` means that your database is
  still the one of S03. Before your approval of S04 that is right. Afterwards follow [`docs/runbooks/S04_LOCAL_UPGRADE.md`](../../docs/runbooks/S04_LOCAL_UPGRADE.md).
- After `make down`, goals, events and workflows are still there. Start both commands again.
- To see Temporal's web page, use `make up PROFILE=workflow-ui` instead of `PROFILE=workflow`, then open
  `http://127.0.0.1:58233`. If Temporal is already running, stop the stack first with `make down`: both use the same port.
- `make worker` uses the program `setpriv`, which Linux has. On macOS it may be missing.
- Use one database at a time with this Temporal: `docs/runbooks/MONITOR_FINDINGS.md`, section 6.

`make temporal-check` tests only that the Temporal image runs on this computer. It uses a stack of its own.

What to do when the monitor reports something: `docs/runbooks/MONITOR_FINDINGS.md`. How to change the workflow code, and how
to go back: `docs/runbooks/WORKFLOW_VERSIONING.md`.

## S04: agent role

S04 adds one more database role, `revenueos_agent`. Only one program uses it: the agent worker, the program that talks to the
model. The role can read the text of a goal only while a model call for that goal is open, and it can write the result of that call.
Migration 0005 needs the role and refuses with `target_role_missing` without it. The exact rights are in
`docs/decisions/S04-ratified.md`, section 2.

**Throwaway stacks** (the gates, the demos, `STACK=gate`) create the role by themselves. There is nothing to do.

**Your own stack stops here on purpose until you approve.** The new role is allowed there only after the owner has approved the S04
pull request. Before that, `make migrate` and `make test` print `STOPPED, nothing was changed`, and the operator step prints
`refused`. Both are right: your database keeps working as before. No program sets the approval for you.

After you have approved it, follow [`docs/runbooks/S04_LOCAL_UPGRADE.md`](../../docs/runbooks/S04_LOCAL_UPGRADE.md). It works from S01, S02 and S03. `make upgrade-status`
says where your databases are, and `make upgrade-local` does all missing steps in one go, but only after your approval. The guide says how.

The order on every stack: stop the workers and the relay; `before-migration` of `s02-`, `s03-` and `s04-operator.sh`; migrate;
`after-migration` of the same three; start the programs again.

**Advisory locks (SR-153).** Only the app and the owner role may take them. Throwaway stacks set that by themselves, as part of
`s04-operator.sh before-migration`. On your own stack it is a step of its own, `lock-rights`, for after your approval of that pull
request: [the guide](../../docs/runbooks/S04_LOCAL_UPGRADE.md#the-step-for-the-advisory-locks). After a restore, or a new version of
PostgreSQL, run `after-migration` again: it says if the rights are gone.

### S04: a terminal with the key of an AI provider

**S04 has no connection to a real AI provider, and no switch for one (D-62).** The only model is the mock, a small program of our
own. No key is needed, and none is ever used.

If your terminal has a setting of an AI provider, for example `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL` or `OPENAI_API_KEY`, **no worker
starts**, also if the setting is empty. You see `startup_refused:config:` and the name of the setting, and `make worker` says `FAILED`.
This is on purpose: a key in the terminal means that somebody expects a real model, or that a real key would get into a program that
must not have it. The value is never shown. The API does not look at these settings.

Start `make worker` without them. For example:

```bash
env -u ANTHROPIC_API_KEY -u ANTHROPIC_BASE_URL -u OPENAI_API_KEY make worker
```

This is only for this one command; the terminal keeps its settings. If it names another setting, add `-u` and that name. The full list
is `PROVIDER_PREFIXES` and `PROVIDER_NAMES` in `apps/workers/src/revenueos_workers/config.py`.

Budgets, goals that stand still, and the time zone of the money counters: `docs/runbooks/MODEL_CALLS_AND_BUDGETS.md`.

## Rotating local passwords (Q-83 (ADR 1), S01-ratified §8.4)

Older checkouts used `local-*-not-a-secret` placeholders that are now public in git history. Run
`make rotate-local-passwords` (add `ALL=1` to rotate every password) with the local stack up. It:

1. refuses any target but the `revenueos-local` project (named volume `revenueos_local_pgdata`, `127.0.0.1` port,
   pinned image), and refuses in CI;
2. replaces each password in `infra/local/.env` that is a placeholder form (`example-*`, `*not-a-secret*`), shorter
   than 24 characters, or present anywhere in this repository's history with `secrets.token_hex(24)`, and re-derives
   the `*_DATABASE_URL` lines (file stays mode 600; values are never printed);
3. applies them with `ALTER ROLE` in one transaction as the superuser over the container's Unix socket (the Q-61 (ADR-Q2)
   operator path). Only SCRAM verifiers computed on the host are sent, via `docker compose exec -e NAME` and psql
   `\getenv`, so no plaintext password reaches argv, the server log or `pg_stat_activity`;
4. checks over TCP that the owner, app and (if provisioned) inspector roles log in with the new values and are refused
   with the old ones. The superuser is never tried over TCP (A-13); its stored verifier is compared instead.

Re-running is safe: fresh values are kept and the roles are re-converged to the file. An interrupted run leaves
`infra/local/.env.rotate-pending` (git-ignored, mode 600), which the next run applies. The gate stack needs nothing:
it initialises a fresh tmpfs cluster from `.env` on every `make gate-a07`. The script also accepts
`--disposable revenueos-rotatetest-<id> --env-file FILE` for tests against a throwaway tmpfs project.

`make test-rotation` (SR-22) is the committed test of this tool. It starts its own `revenueos-rotatetest-st<random>`
project (tmpfs data, a free port that is neither 55432 nor 25433), writes an env file generated from `.env.example`
into a private temporary directory, and checks: the refusal guards (CI, gate/local/malformed/absent projects,
`--env-file` without `--disposable`, the real `.env`, the dev port, a wrong port, a non-local profile), stale
detection for each reason, new values accepted and replaced ones refused (owner, app, inspector), idempotency,
`--all`, resuming from a pending file written before and after the database change, refusal of an invalid pending
file, and that no value or SCRAM verifier reaches the tool output or the server log. It never reads or writes
`infra/local/.env`, does not take the operator's rotation lock, and removes its project and files at the end. It
does not run in CI: the tool refuses to run when `CI` or `GITHUB_ACTIONS` is set, by design, and running it
there would need a reviewed change to that guard.

Operator windows (SR-12, SR-22): `make inspector` records its superuser window in
`build/test/operator-windows-<stack>.txt`. The file's first line is `# container <id>`; `make up` and
`make inspector` start it fresh whenever the stack's postgres container changes, so it holds only windows for the
container whose log `make audit-superuser` reads, and that target ignores a file recorded for another container.

## How data persists

* PostgreSQL data lives in the named volume `revenueos_local_pgdata` and Temporal's SQLite file in
  `revenueos_local_temporal`. The gate stack keeps its data on tmpfs only (gone after `make gate-down`). The volume names are fixed, so
  they don't depend on the checkout directory name.
* `docker compose down`, `stop`, `restart` and a host reboot all keep the volumes.
* `db/init/*` runs **only** when the PostgreSQL volume is empty, the first time. Editing an init script has no
  effect on an existing volume. To re-run it, remove the volume deliberately (see Safety below).
* Postgres is initialised with `--data-checksums` and SCRAM-SHA-256 host auth.

## How the S01 restart-persistence test should use this (ROS-008)

Exit criterion "restart preserves data" (kickoff §4, blueprint §16.3 day 10). Suggested shape (ROS-008 owns the
implementation):

1. `up -d postgres` and wait for `healthy`. Run migrations as `revenueos_owner` against `revenueos_test`.
2. As `revenueos_app`, `POST /v1/goals` (synthetic tenant), then record the goal id and outbox row.
3. `docker compose -f infra/local/docker-compose.yml --env-file … restart postgres`, or `down` followed by `up -d postgres`. **Never `down -v`.**
4. Wait for `healthy`, reconnect with a **new** connection pool, and `GET` the goal. Assert that the goal and
   its single outbox event are present and that a same-key replay still returns the original goal.
5. Optional: a crash variant (`docker kill revenueos-local-postgres-1`, then `up -d`) checks WAL recovery of
   committed transactions as well as a clean shutdown.

The S00 manual check of this flow is in the agent status report: a row written before `down` was read back after
`up`, and the init script did not run a second time.

Test isolation: tests use the `revenueos_test` database, never `revenueos`. If ROS-008 picks testcontainers
instead, it should reuse the same image tag and the same `db/init` script so the role model matches.

## Safety notes

* **Localhost only.** Every published port is bound to `127.0.0.1`. Don't change it to `0.0.0.0` or put the stack
  behind a tunnel.
* **Never point this at, or copy it to, a non-local environment.** The `.env` values are placeholders. Staging, pilot
  and production use AWS Secrets Manager/KMS with workload identity and are provisioned only by reviewed
  Terraform/OpenTofu from S10 onward. No production host, DSN or credential may appear in `infra/local/`.
* **No destructive reset command.** This directory ships no `reset`, `clean` or `down -v` helper, on purpose
  (blueprint §15.4). If someone later adds one (for example `make reset-local`), it must:
  (a) refuse unless `REVENUEOS_ENV=local`; (b) refuse if any DSN host is not `127.0.0.1`/`localhost`;
  (c) name the exact `revenueos_local_*` volumes instead of using a wildcard; (d) require an interactive typed
  confirmation; (e) be impossible to run in CI or cloud profiles.
* A deliberate manual wipe of local data looks like this, and you must type it yourself:
  `docker compose -f infra/local/docker-compose.yml --env-file infra/local/.env down` and then
  `docker volume rm revenueos_local_pgdata`.
* **Synthetic data only.** Don't load customer exports, real contact lists or provider credentials, even locally.
* Containers run with `no-new-privileges` and capped json-file logs. MinIO's browser redirect is disabled.
* Temporal `start-dev` has no auth and no TLS. It is acceptable only because it is bound to loopback and holds synthetic workflows.

## Image pinning and supply chain

Every image is pinned by tag **and** multi-arch index digest and pulled through `mirror.gcr.io` (Google's mirror of
Docker Hub official images; Docker Hub itself is rate limited). Verified 2026-12-12 with
`docker buildx imagetools inspect`. `make scan-pins` (S01-SEC-75) fails on any tag-only image. Update tag and
digest together in one reviewed change.

* `mirror.gcr.io/library/postgres:17.12-bookworm@sha256:1eff563f6c868b9b433566e9f3cf6e5c79fbd3b95bf70ec7277d376cdbfc50d7` (PG_VERSION `17.12-1.pgdg12+1`)
* `mirror.gcr.io/temporalio/temporal:1.10.2@sha256:ab03d4a30532dab7c630599232e4c85b860e8bc874e0d3cb839855d7c373ac00`
* MinIO: **removed** (see Gaps)

## Known gaps

* **MinIO removed in ROS-001.** MinIO no longer publishes `minio/minio` on Docker Hub, and `quay.io` could not be
  reached from the S00 agent sandbox, so the pinned tag was never pulled. Before the `storage` profile is
  used, verify that the tag exists, pin its digest, and settle the licensing and distribution question in an
  ADR (MinIO community edition is AGPLv3 and its binary distribution has changed). Alternatives include another
  S3-compatible server, or leaving local S3 out until object storage is actually needed.
* The Temporal dev server is a single process backed by SQLite. It does not represent production Temporal (OPEN-04).
* **RLS policy pitfall for ROS-004.** In a pooled session, once a transaction has used `SET LOCAL app.tenant_id`,
  `current_setting('app.tenant_id', true)` returns `''` (not `NULL`) in later transactions. The §9.2 sample
  policy `current_setting(...)::uuid` then raises `invalid input syntax for type uuid` instead of returning
  zero rows. This was observed in S00. Write the policy with `NULLIF(current_setting('app.tenant_id', true), '')::uuid` and
  add a negative test for "missing context after connection reuse".
