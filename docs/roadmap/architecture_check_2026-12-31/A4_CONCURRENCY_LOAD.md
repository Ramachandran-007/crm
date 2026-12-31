# A4: Many things at once, fast (concurrency, load, network, and the parallel build)

> **Status: design only, saved on 2026-12-31. Not in force, not signed, not built.** Written by one of six agents that each checked one area. Decisions in it are proposals; which of them count stands in `BUILD_PLAN.md`. Line numbers belong to the versions of that day.

Date 2026-12-31. Design only. Nothing was run against a database, Temporal or Docker; one small calculation in plain Python is named where it is used.
**R** = `the S05 build tree` (S05 being built; code lines are from there). S05 to S10 = the designs named in the brief. LOCK = `s09/LOCK_ORDER_S04_S09.md` v0.17.
Marks: **C** read in the code · **M** measured earlier, with source · **T** target, not measured · **A** my assumption · **W** web search summary, page itself not opened (the pages could not be reached from here).

---

## 1. What exists

| Topic | Where | Enough? |
|---|---|---|
| Lock order for all stages, fair gates, two halves of a protective act | LOCK, places 1 to 15. Reviewed; A1 to A3 of its proof are still to run, its mark W stands. I found no fault in the order and change nothing in it | yes, after A1 to A3 |
| Tenant lock (S05 B1b): gate, then row, both shared, so effects of one tenant do not wait for each other | R `persistence/advisory_locks.py`, `effect_guard.py` (C) | yes |
| Outbox, lease, token, retry, quarantine | R `workers/queue.py`, `relay.py`, `config.py:195-204` (C) | partly: §2.2 |
| Fair sharing between tenants in the relay | At most 3 of a batch of 5 per tenant (`queue.py:50-70`, C) | **no: two busy tenants are enough to keep a third one waiting**, §2.2 |
| Fair sharing for model calls and goal work | One queue `goal_control`, one queue `agent_model`, 5 and 4 places for everybody (`activity_worker.py:27`, `agent_limits.py:112`, C) | **missing** |
| Queue names by kind of work | adr-003:18 and blueprint 13.2 name six. Built: `goal_control`, and `agent_model` instead of `agent_reasoning` (`agent_runs.py:49`, C). S07 adds `outbound_high_trust`, S08 `webhook_consumer` | partly |
| No double goal, command, send, webhook | Idempotency keys (`api/store.py`), inbox row per event, one action = one try (S07 §7.4), signed event ID (S08 §6.2) | yes |
| Connection pools | API 5, activity worker 5, agent 5, relay 1 + 1, others 1 or 2. No overflow (`engine.py:43-46`, C) | partly: no total for all programs |
| Limits on time in the database | Relay, purge, monitor and agent roles: 15 or 60 s. Activities: 5 s. **App role: none** (`role_catalog.py:479`), and the API sets only `lock_timeout` (`engine.py:49`, C) | **missing for the API** |
| Behaviour of the API when full | A request waits for a connection up to SQLAlchemy's default of **30 s** (`engine.py` sets no `pool_timeout`, C), then 503. No limit on requests in progress (`api/cli.py:83-95`, C) | **missing** |
| Rate limits | "There is no rate limiter yet" (`api/app.py:377-379`, C). Planned: S10 §11.3 | designed, not built |
| Load model | Invented stand-in in S10 §10.2; the owner must confirm (S10 B13) | designed |
| Performance numbers | `docs/evidence/s02_baseline/BASELINE.md` (M, 2026-12-25, S01 and S02 code only) | old; the script no longer fits, §2.4 |
| Table growth | Only `goal_requests` is cleaned. `outbox_events`, `domain_events`, `consumer_inbox`, `audit_log` grow for ever (C) | missing; S09 §9 brings retention for content |
| Offline phones | S06 §6.2, §6.3: no queue on the device; "Send again" by the person with the same key | yes, one gap: §2.6 |
| Streaming | S06 §3.4: polling with a cursor, not SSE | right for now |
| Automatic tuning | Nothing | §2.7 |
| Building S06 to S10 side by side | Each design has a package list for itself; nobody has laid the five lists on top of each other | **missing: §2.8** |

---

## 2. Decisions

### 2.1 Hot spots: rows and locks that everybody meets

| Spot | How bad | Decision | Sign that would change it |
|---|---|---|---|
| `spend_months`, one row for all tenants, `FOR UPDATE` (`usage/ledger.py:282`) | 50 tenants at once: all done after 287 ms (M, S04 design appendix, line 855), so about 170 reservations a second. The invented load needs less than 1 | **Keep.** It makes the money limit exact. It stays the last lock of the transaction | Wait for this row p95 over 50 ms, or over 50 reservations a second. Then: a daily share for each tenant, reserved from the month in one step. *Not* a sum of several rows read without a lock: it overspent in the test (M, same place, "COUNTER-EXAMPLE") |
| Platform gate (S07), every effect of all tenants shared | Shared locks do not wait for each other. Only a platform stop makes others wait, at most as long as the longest transaction (5 s) | **Keep** | – |
| Tenant gate and identity lock 5001 | Suspension: rare. 5001: one storing step per tenant; it uses indexes (`evidence/identity.py`, C) | **Keep** | Wait for 5001 p95 over 500 ms in one tenant |
| `goal_locks`, one per goal; `connector_locks`, one per connector | Sends of one goal go one after the other. Needed for exact counters | **Keep** | – |
| One relay process | It delivered 75 to 90 events a second in S02 (M). Since S03 each delivery also calls Temporal: **not measured** | **Keep one** (S10 §11.2, SR-160). First make it fair and quicker to notice (§2.2) | Oldest event over 5 s for 10 minutes at normal load. Then E22 of S10, then two relays |
| Five places of the activity worker for everything, also for the settling of stops (S07 D6, S08 §6.2) | Slow work of one tenant can fill all five. A stop counts at once all the same, but "settled" comes late and calls somebody after 30 s | **Own queue `protection` with 2 places of its own**, for settling only (S07 E8, E9) | – |

### 2.2 No tenant starves another

**The fault.** The claim takes at most 3 events per tenant, then the five **oldest** of all. With one busy tenant that works. With two busy tenants the batch is always 3 + 2 of theirs. I put the ordering rule into a small Python model (no database): two tenants with 200 waiting events each, then one event of a third tenant. **The third waits behind 400 events; with the change below it is among the first 3.** With 6 busy tenants: 1,200 events against 7.
The records say something milder: S02 design:443 "with more busy tenants than `batch`" (6), and SR-102 "first attempts are not affected" (S02_GATE:100). Both hold for one busy tenant only. No event is lost and pause or stop do not depend on it, so this is about waiting, not safety.

| Part | Choice | Best alternatives, and why not | Cost | If it fails |
|---|---|---|---|---|
| Relay | Order by the place within the tenant first, then tenants not served in the last batches, then age. The same for retries, one per tenant in turn (closes SR-102) | A larger batch: only moves the limit and makes the lease longer. One relay per tenant: many processes, and S10 allows one relay | One statement, a small list in memory, tests. No right, no table | List lost after a restart: a little less fair for one round |
| Relay, delay | Look every 200 ms while something was delivered in the last 10 s, otherwise every 1 s. Today's delay is 505 ms in the middle and 966 ms p95 (M) and comes from the 1 s wait | `LISTEN/NOTIFY`: a session of its own, lost messages after a cut, so the look is needed anyway | Up to 5 looks a second; one look took 0.6 ms with 50 waiting (M, S02 design:447) | As today |
| Goal work and model calls | **Temporal fairness key = tenant,** set once where the relay starts the workflow; activities inherit it (SDK docstring in the installed 1.38.0, C). Generally available since May 2026, also for own servers (W1); own servers may need `matching.enableFairness` (W2) | A limit of open calls per tenant counted in the database: exact, but leaves places empty when only one tenant works, and needs a new outcome in the contract. A queue per tenant: many workers; only for a contract that pays for it (13.2) | One argument in `consumer.py`. Running goals have no key and share one | Falls back to first come, first served |
| Agent worker | The role allows 5 connections and one process needs 4 + 1 (`agent_worker.py:27`, `role_catalog.py:476`, C). **So a second agent worker cannot run,** not even for the minute of a changeover, nor in S10's N10-69 with "two copies of each worker". Set the role's limit to 10 with the next migration that needs an owner review | A smaller pool per process: then calls wait for connections | One number in the catalogue, operator step | Second process refuses to start; the first goes on |

**Not checked:** whether the fairness key survives "continue as new"; whether the pinned local server (`temporal:1.10.2`) has fairness switched on. The test in A4-06 answers both.

### 2.3 When the system is full

**One rule: decide early, refuse clearly, keep a lane for safety.**

1. **Safety lane.** Pause, cancel, every stop, opt-out, withdrawal and sign-out get their own small pool (2 connections) and 4 places in each API process. Today they share five connections with everything (C), so 40 slow reads hold up a pause for as long as they last. S10 §11.3 says these acts are "never limited"; without the lane that is true for the counter only.
2. **Short waits.** Waiting for a connection: 2 s (T) instead of 30. Then 503 and `Retry-After`, a random 1 to 5 s instead of always 2, so that not all come back together.
3. **Places.** At most 32 requests in progress in one API process, at most 8 of one tenant (T). Over the tenant's share: 429. Over the total: 503. Both only before anything is stored.
4. **`/health/ready` must not wait behind the crowd.** It uses the same pool (`app.py:456-461`, C). A busy API would report "not ready", be taken out, and its load would push over the next one. It gets one connection of its own and says "not ready" only if the database or its version is wrong.
5. **Limits of the API's transactions:** role settings as for the other four roles (statement 15 s, lock 5 s, idle in transaction 15 s) and `transaction_timeout` 8 s per connection; new connection at most 5 s. Without them one hanging API process can keep a goal locked for ever, and a pause of that goal gets 503.

**Refused first, from top to bottom:** exports and long lists → repeated reads of open pages → new goals → chat messages → (waiting, not refused) model calls, research, sends → **never:** acts of the safety lane, correctly signed webhooks (S08 §6.1), settling of money.

**What the person sees:** never a spinner without end. New goal: "We are busy. Your goal was **not** taken. Your text is still here. Try again in 4 seconds." Reads: the last known state with its time and "updating slowly". Waiting work: "In the queue since 14:02. Nothing is wrong."

**Limits per tenant and person** (T, to be set by the first load run): reads 10 a second per person, burst 40; new goals 30 a minute per tenant; other commands 2 a second per person.
**Where the count lives:** in the memory of each API process, limit divided by the number of processes. *Not Redis:* a new part, a new secret and a second place for tenant data, to count something that may be off by a factor of two. *Not PostgreSQL:* a write for each read. What must be exact (money, sends) is exact in the database already. **S10 §11.3 calls this limiter "exact"; with two API processes it is not.** The word should be "per process".

**Connections against the server.** The compose file sets no `max_connections` (C); the default is 100 (known, page not opened). Amazon's default depends on memory: `LEAST(DBInstanceClassMemory/9531392, 5000)` (W3).

| Program | Now | Proposal after S10 (T) |
|---|---|---|
| API: ordinary / safety / approver (S07) | 5 / – / – | 8 / 2 / 2 |
| `revenueos-web`, sign-in (S09) | – | 3 |
| Ingress: look-up / storing (S08 names only the 3) | – | 3 / 5 |
| Relay + dispatcher | 1 + 1 | 1 + 1 |
| Activity worker / protection queue | 5 / – | 5 / 2 |
| Agent worker | 5 | 5 |
| Sender, inbound worker | – | 4, 3 |
| Monitor, purge, auditor, import | 2, 1, –, – | 2, 1, 1, 1 |
| **One of each** | **20** | **49** |

Rule: twice this sum (changeover: old and new at once) + 10 for operators ≤ `max_connections`. 2 × 49 + 10 = 108. **So 100 is too small once S08 is in;** set 200 on purpose, with a file that CI adds up (A4-02).
**A pooler (PgBouncer, RDS Proxy): not now.** With twelve logins it makes twelve small pools. And a trap: our `lock_timeout` travels as a start option; PgBouncer refuses unknown start options, or drops them if told to ignore them (W4), so the limit would vanish silently. Item 5 above (limits at the role) removes the trap. Sign: the rule fails although pools are small. What RDS Proxy does with our settings: not checked.

### 2.4 Targets and how they are measured

All are targets. First two and the last from blueprint 13.3; the others are mine.

| What | Target | Known today |
|---|---|---|
| Goal accepted, p95 | 800 ms | 126 ms with 8 clients, one API process, 5 connections (M, S02 code). Since then S04 added a money check: not measured |
| First sign of life in the chat, p95 | 2 s | – |
| Pause or stop stored **while the system is full**, p95 | 1 s | – |
| "Settled" after a stop, p95 | 10 s (alarm at 30 s: S07) | – |
| Commit to delivery by the relay, p95 | 500 ms | 966 ms (M, S02) |
| A model call waits for a place, p95 | 30 s; never over 300 s (then it is given back) | – |
| A quiet tenant beside a busy one | At most twice as slow as alone | Today no bound, §2.2 |
| Read of an open page, p95 | 200 ms | 82 ms with 8 clients (M, S02) |
| Accepted goals lost, sends without a right, rows of another tenant | 0 | tests of S01 to S04 |

- **The baseline script is out of date** (read, not run): `tests/perf/baseline.py` starts the relay without a Temporal address; since S03 the relay refuses that (`config.py:153`). Its relay part therefore works for S02 trees only. Repair it, then measure S04 against S05 before S05 merges.
- **Load script:** requests at fixed times, whether answers came or not (S10 §10.2). *Choice:* a small Python program in `tests/load`. *k6* (named in 13.3): a new program to pin and check; take it in S10b if staging needs more load than one Python process gives. *Locust:* waits for answers by default, which hides slowness (known, not checked again).
- **Four runs:** normal; tenfold for 5 minutes; one tenant with half of everything; rising until something breaks. The report names the first limit.
- **How much one process carries (sum, not a measurement):** an open page asks up to 90 times a minute (S06 §3.4). 40 people = 60 requests a second; one API process did 127 small reads a second (M), and S09 adds a session check. So: **one question per look, "anything new since version N?"**, and other reads only after a yes. That is 20 a second. Two API processes from the pilot on.
- **Slow statements:** `pg_stat_statements` and a log line over 250 ms **without values** (`log_parameter_max_length = 0`), because values can hold personal text. A test asks PostgreSQL for the plan of the 15 most used statements and fails if one cannot use its index.
- **Streaming (SSE): not now.** Answers are shown only after they are checked as a whole, so there are no words to stream. Sign: more than a third of all requests are looks without news and the API is over 60 % busy.

**Growth and partitioning: not now.** The keys do not contain the time (`outbox_events` by ID, its receipt key, version per goal), and PostgreSQL wants the partition column in every unique key (W5). Instead:
- `outbox_events` is changed at least twice per event: its own autovacuum settings (scale factor 0.02) with the next migration.
- The relay's check at each start reads **all** published events of each tenant it knows (`dispatcher.py:58-66`, C), so starts get slower for ever. Limit it to 7 days; the database's receipt key guards the rest.
- Sign for partitions: a table over 50 million rows or 50 GB, or cleaning cannot keep up. `audit_log` goes first, by month.

### 2.5 General caching

**Rule: an answer about rights, tenant state, stops, roles, money or the state of a goal is never cached.** A stale "yes" is a broken promise. (AI answers: another area.)

| Place | Decision | Danger and guard |
|---|---|---|
| Files of the app with a hash in the name | Long cache, also at a CDN later (S06 §8.2) | None: no data. The start page stays `no-cache` |
| `/v1`, `/session` | `no-store`, as today | A shared cache would mix tenants |
| Inside one process: release, vocabulary, prompts, rubric, keys of the sign-in provider (10 min, S09 §5.3) | Yes. Fixed files, checked by hash | Key = hash, never a name |
| Results per tenant in the memory of the API | **No** | Two processes, two truths; a forgotten tenant in the key shows foreign rows, and row security cannot help there |
| Redis or similar | **Not now.** It would need its own tenant separation, secret, backup rule and erasure | Sign: the same read is over 30 % of database time after §2.4, and may be 5 s old by contract |
| Sums for reports | A table in PostgreSQL with tenant, row security and "as of" time | Shown with its time |
| Read replica | Not now; never for a check before an effect (13.2) | Lag |

### 2.6 Network trouble

**Only one layer repeats.** Otherwise 3 × 3 × 3 tries hit a sick service.

| Path | Limit on time | Who repeats | Notes |
|---|---|---|---|
| App → API, reading | 10 s | The app: 2, 4, 8 … 30 s, each with a random part of 20 %. **Already on the S06 branch** (`s06/tree/apps/web/src/api/live.ts:33-36`, C) | S06's design text does not mention the random part. The loop does not use `Retry-After`; it should wait at least that long |
| App → API, writing | 15 s | **Only the person**, with the same key (S06 §6.2) | |
| API → PostgreSQL | §2.3 | Nobody | |
| Relay | 10 s per event | The relay, 1 to 300 s (C) | One relay, so no crowd and no random part needed |
| Workflow → activity | 10 s | Temporal, 1 to 60 s, 10 times (C) | At most 5 at once, so no crowd after an outage |
| Model | 150 s | A new reservation, 5 per phase | See breaker |
| Send | 20 s | **Nobody** (S07 §7.4) | |
| Webhook in | 10 s for the body | The provider | |

**Circuit breaker.** *Choice:* only in the agent worker and for real sources, in the memory of the process. After 5 failures in a row that say "provider away", the worker **stops taking calls**, tries one after 30 s, then 60 to 300 s. Reason: a call that ran and failed counts towards 5 per phase and then the goal is blocked; a call nobody took does not count (`ledger.py:235-245`, C). So an outage must stop the taking, not burn the tries. *Not* a shared breaker in the database: a wrong process could stop all. *Not* a library: about 40 lines. The database needs none: short waits do it. Sends: S07 §7.5, three `unknown` stop the tenant. If the breaker fails, the old limits still hold.

**Slow clients.** The entrance gives headers 10 s, body 10 s, an answer 30 s (S10 §11.3 says "time limits" without numbers).

**Phone gone and back.** S06's way is right. **The gap:** keys are deleted after 7 days (`goal_requests`). A page left open longer and "Send again" makes a second goal. The app throws an unsent text's key away after 24 hours and asks "Send as new?".

### 2.7 The optimiser

| May change by itself, within fixed bounds | May never change by itself |
|---|---|
| Relay look: 200 ms to 1 s | Money limits, limits per tenant for sends, estimates |
| Relay batch: 1 to 20 (start check holds the lease rule) | Number of tries, above all for sends; lease, transaction and call limits (one depends on the other) |
| Places in the activity worker: 2 to 10, never more than its pool | Lock order, isolation, rights, row security |
| Copies of API and workers: 2 to 6, never more connections than §2.3 allows | More than one relay (SR-160); the safety lane; the protection queue |
| Waiting time of the app when the server is busy: 2 to 30 s | Thresholds of evals, retention, policy, prompts, model choice, indexes, code |

**How:** stage 1 (now): fixed values and a report "I would change X because Y". Stage 2 (after a baseline in staging): one step up or down, at most one change in 10 minutes, back to the start value if the target gets worse, every change recorded, one switch turns it off. *Not* the SDK's resource tuner: it looks at CPU and memory; our limit is connections. *Not* a learning system: nobody could explain a bad night. If it fails: the start values.

### 2.8 The build itself in parallel (topic 7)

**Files that several stages change** (from the package lists S05 §19, S06 §18, S07 §17, S08 §16, S09 §16, S10 §19). "Changes so far" = commits in R that touched the file, of 163.

| File or folder | S05 | S06a | S06b | S07 | S08 | S09 | S10 | Changes so far | Split or order |
|---|---|---|---|---|---|---|---|---|---|
| `packages/contracts`: `__init__.py`, version, 36 schema files; the pin in 9 `pyproject.toml`; `uv.lock` | B2 | C4a | C4b | E2 | D1 | F1 ×2 | – | 10 / 12 | **Worst conflict: a new version changes every schema file and nine pins.** Stages add new modules and import them directly (S06 has done this already). Only the integrator exports and raises the version, with one command |
| `contracts/events.py`, `columns.py` | B2 | – | C4b | E2 | D1 | F1 | – | 8 | One file per area, joined in `events.py` |
| Migrations 0006 to 0012 | B1b, B3 | – | C9 | E3 | D2 | F2 ×2 | G3 | – | Numbers stay as designed. On a branch each hangs on the last merged one; at the merge one line changes. **Never two open migration pull requests** |
| `role_catalog.py` (969 lines), `catalog.py`, `seed.py` | B1b, B3 | – | C9 | E3 | D2 | F2 | G3, G6 | 7 | Folder `role_catalog/` with one file per stage, joined by a small `__init__`; the test against the live database stays one |
| `effect_guard.py`, `advisory_locks.py`, `check_shared_rows.py` | B1b, B3 | – | – | E3 | D2b | F6 | G5 | – | **No split. Strictly one after the other, one author:** S05 → S07 → S08 D2b → S09 → S10 |
| `api/app.py` (677), `store.py` (839), `capabilities.py` | B1b, B10 | C10a | C10b | E10 | D2b, D10 | F9 | G6, G7 | 8 | `routes/<area>.py` and `stores/<area>.py`; `app.py` keeps checks and one list of routes |
| `goal_workflow.py`, `activities.py`, `runs.py`, histories | B9 | – | C11 | E8 | – | – | – | – | One after the other; every change keeps old histories. New kinds of workflow in new files (S06b, S08, S09 do so) |
| `workers/monitor.py`, `purge.py`, `consumer.py`, `relay.py` | B1b, B1c, B10 | – | C11 | E9 | D9 | F8 | G7, G9, G11 | – | `monitor/` and `purge/` with one file per finding or job; the route table of events as data |
| `policy/release.json`, `tools.py`; `agents` prompts, mock | B7, B8 | – | C11 | E4, E7 | D5 | F6 | – | – | One entry per tool in a file of its own; the hash is made at the merge |
| `usage/ledger.py` | – | (new file) | C11 | – | D2b | – | – | – | S06b before D2b |
| Root `pyproject.toml`, `uv.lock` | B1 | C12a | C12b | E1 | D12 | F3 to F8, five new packages, **no package owns the root files** | G1 | 12 | Integrator only. **Put all planned empty packages in once** (§ below) |
| `Makefile` (647 lines) | B1, B13 | C12a | C12b | E1 | D12 | F12 | G1 | **22** | `include make/*.mk`, one per stage |
| `ci.yml`, `gate-fi.sh` | B13 | C12a | C12b | E13 | D12 | F12 | – | 14 | One reusable job, one line per stage in a list; one part file per stage |
| `tests/ci/check_*.py`, counts in `check_gate_report.py` | B1, B12 | C1, C12a | C9 | E1, E3 | D2, D12 | F2, F3 | G1, G2 | **27** | Rules stay in code, **lists move to `tests/ci/lists/<stage>.toml`**; counts are added up from there. QA and the security reviewer own the rules |
| `tests/{security,acceptance,failure_injection,fixtures}`, `gate_exclusions.toml` | B12 | C13a | C13b | E12 | D13 | F11 | G5, G6, G10 | 9 | New files per stage; `fi_stack.sh` one after the other |
| `ADR_QUESTIONS.md`, `FROZEN.toml` | B0 | C0 | C0 | E0 | D0 | F0 | G0 | 15 / 28 | Integrator only, at the merge |

**Which stage really needs which** (not only "is numbered after"):

| Stage | True needs | Can be built before them | Must wait |
|---|---|---|---|
| S06a | S05's root files, contract | Almost done on branches | Exports, routes, wiring |
| S06b | S05 B8 to B10; S06a | Voice package with mock, cards, migration 0007 | Reading path (C11) |
| S07 | S05 B7 to B10. S06b only for the contract order and the screens (E11), **not for the engine** | `decide_action`, templates, rendering, table of steps (pure functions) | 0008's rights (owner review), guard, sender. E5: place open (Q-344) |
| S08 | S07 E3 for holds, suppressions, actions | Opt-out detector and phrase list, signature check, time rules for slots (pure) | `process_inbound`, booking |
| S09a | S07 for approvals and step-up; S06a's web server | Reading the standards (FS), fake sign-in provider, `packages/egress`, chain form | Effect guard, sessions wiring |
| S09b | S07, S08 (what must be erased) | Seal and check as pure functions | Erasing |
| S10 | S07 to S09 for the restore (G3, G5) | G1 images, G2 Terraform text, log gaps, load script | Epoch, reconcile, rights split |

**Two conflicts between designs that the order must settle:**
- S05 §9.6 (`S05_RESEARCH_DESIGN.md:791-803`) lists four contract changes that "come before a screen shows accounts (S06)". S06's contract package C4a (`S06_PWA_DESIGN.md` §18.2) has none of them, and number 2 needs a migration, which S06a does not have. *Proposal:* accounts are not shown in S06a; numbers 1, 3, 4 go into C4b and number 2 into 0007 (C9).
- S09's F1 (`S09_IDENTITY_DESIGN.md:736`) names contract 0.12.0 only; line 84 plans 0.13.0 for S09b. *Proposal:* F1 in two parts, like F2.

**The order I propose:**

1. **Lane 0, now, beside S05:** new files only, on branches, no shared file touched. List in §4.
2. **Window 1, after S05's B13, one person, one or two pull requests, nothing else merges:** the splits above, plus all planned empty packages once (`voice`, `actions`, `inbound`, `meetings`, `identity`, `egress`, `audit`, `privacy`, `observability`, `apps/web-server`, `apps/ingress`; `channels` only if Q-344 says yes). Pure moves: every suite green with unchanged expected results, and no statement, right or schema changes.
3. **Wave 1, side by side:** S06a finish · S06b (0007) · S07 pure parts · S09 FS, F3, F5 · S10 G1, G2, log gaps.
4. **Wave 2:** S07 engine (0008) · S06b reading path · S08 pure parts · S09 web part against the fake provider.
5. **Wave 3:** S08 (0009, D2b first) · S07 screens · S09 catalogue tests.
6. **Wave 4:** S09a, S09b (0010, 0011) · S10 G4, G9, G11.
7. **Wave 5:** S10 G3 (0012), G5, G7, load and chaos. This wave cannot be earlier: it changes triggers of S07 to S09.

**Rules for the lanes.** (a) One **integrator** merges, in the order contract → migration → code → tests → CI, one pull request at a time. (b) Each package has its paths in one file, `docs/process/OWNERS.toml`; CI refuses a pull request that touches a foreign path, or two open packages with the same path. (c) A branch takes over `main` at least daily. (d) Each worktree has its own port range and stack name (`free_test_port.py` and `fi_stack.sh --project` allow it, C). (e) **The machine is the narrowest place, not the number of agents:** timed runs disturb each other, so one queue lock lets one gate or timed run go at a time. (f) Gates stay one after the other and stay the owner's. Building ahead is not advancing a stage; nothing of S07 or later merges before its gate allows it.

*Alternatives:* **One long branch per stage, merged at the end:** the contract and catalogue conflicts all come at once, at the worst time. **No split, only waiting:** safe, but then S06 to S10 are one line and gain nothing. *Cost of the choice:* window 1 stops all merging for its duration and touches files that reviews have read; so the reviewer checks that it only moves. *If it goes wrong:* revert the pull request; branches of lane 0 are not affected.

---

## 3. Real situations

| No. | What happens | What the system does | What the person sees | Test |
|---|---|---|---|---|
| 1 | Two large customers each import work and create 200 goals; a small one creates one | Relay takes tenants in turn; the fairness key does the same for model calls | Small customer: work begins within seconds | A4-05: 2 and 6 busy tenants, place of the third in the order |
| 2 | Monday 9:00, ten times the load | Reads get slower answers, then new goals 503 before anything is stored | "We are busy. Your goal was not taken. Your text is still here" | Load run "tenfold"; count of stored goals = count of 202 |
| 3 | In that moment a person presses Stop | Safety lane, own connection, stored within 1 s (T) | "Stopped. We are checking what had already started" | A4-04: 40 slow reads hold all ordinary connections; stop p95 |
| 4 | Someone inside a tenant runs a script with 500 requests a second | 429 for this person, then 8 places for the tenant; refusals counted, not each written to the audit table (S10 §11.3) | Script: 429. Colleagues in other tenants: nothing | A4-04; quiet tenant at most twice as slow |
| 5 | A phone sends a goal, loses the network, comes back after 5 minutes | Goal was stored once; the app asks what is true; "Send again" has the same key and gets the stored answer | The goal, once | S06 N6-30; key replay test of S01 |
| 6 | The same page is left open for 8 days, then "Send again" | The app has thrown the key away after 24 h | "This text is from last week. Send as new?" | A4-08: clock moved forward |
| 7 | The model provider is away for an hour | The worker stops taking calls; tries are not used up; money for calls nobody took is given back | "Waiting for the AI service since 14:02. Nothing is lost" | A4-07: goal is `running`, not `blocked`, after the outage |
| 8 | An API process freezes in the middle of a transaction on a goal | PostgreSQL ends it after 8 s at most (T) and frees the goal | A pause may need a second try | A4-04: transaction held open, then pause |
| 9 | New release: old and new agent worker overlap | With the limit of 10 both run. Today the second is refused connections | Nothing | A4-06: two processes, eight calls |
| 10 | Temporal away for 10 minutes | Relay waits 1 to 60 s, events stay, API goes on taking goals | "In the queue since …" | Exists (S03 kill tests); add: order of tenants afterwards |
| 11 | A stranger opens 500 connections and sends one byte a second | Entrance cuts them after 10 s; places per address | Others: nothing | S10 N10-53 and N10-54, with the numbers of §2.6 |
| 12 | Two builders both change `role_catalog.py` | CI refuses the second pull request and names the owner of the path | Builder: which package has the file | A4-01: planted double owner |
| 13 | A tenant's sends wait for a slow mail server | Each connector is locked for its own tenant; the sender has 4 places (T), so four slow connectors can fill them | "Waiting to be sent" | S07 E12: five tenants, four slow; the fifth sends within its limit |

---

## 4. Work packages

"Now" = new files on a branch, without waiting for S05. The three packages marked **yes** touch no path of B5 to B13. A4-04, A4-05, A4-06 and A4-07 lie in folders that B8 or B10 own (`apps/api`, `apps/workers`, `packages/agents`), so they start after those are merged.

| ID | What | Stage | Owns | Depends on | Tests and planted faults | Now? |
|---|---|---|---|---|---|---|
| **A4-01** | List of owners per path, check, machine-wide lock for timed runs, command that raises the contract version | Build | `docs/process/OWNERS.toml`, `tests/ci/{check_owners,test_check_owners}.py`, `infra/build/**` | – | Same path twice; foreign path; path without owner; second timed run starts early | **yes** |
| **A4-02** | Connection budget as a file, and a check that adds it up and compares it with pools and role limits in the code | S05 follow-up | `infra/capacity/**`, `tests/ci/{check_connection_budget,test_check_connection_budget}.py` | – | Pool raised, sum too high; role limit below pool; a program missing | **yes** (it will report the agent role: 5 for one process) |
| **A4-03** | Load script with fixed times, four runs, report form; repair of the baseline script; plans of the 15 most used statements | S10 G10, started early | `tests/load/**`, `tests/perf/**` | Runs need a quiet machine | Slow server that would hide its waiting; local number called "SLO"; index removed | **yes** (writing; runs later) |
| **A4-04** | Safety lane, short waits, places, limiter, readiness of its own, time limits for the API | S06a or right after | `api/limits.py` (new), later `api/{app,bootstrap,cli,config,errors}.py`, `persistence/engine.py`, app role in the catalogue. Takes the limiter over from S10 G7 | New file: –. Wiring: B10, window 1; owner review for role settings | Stop shares the pool; limit before the check of the tenant (order 401, 403, 429 must stay); wait of 30 s back; readiness over the crowded pool | no (B10 owns `apps/api/**`) |
| **A4-05** | Fair relay for first tries and retries (SR-102), quicker look, start check limited to 7 days | After S05 | `workers/{queue,relay,dispatcher}.py` | B10 | Order by age only; two and six busy tenants; list of served tenants not used; version N+1 before N | no |
| **A4-06** | Fairness key at the start of a workflow; limit 10 for the agent role; queue `protection` | Key and limit: after S05; queue: S07 | `workers/consumer.py`, one line in the catalogue; queue inside S07 E8, E9 | B10; owner review for the limit | Key missing; key = goal; second agent worker; five slow activities and one settling | no |
| **A4-07** | Breaker for model and source: the pure part, then the worker | S05 follow-up, needed before a real provider | `packages/agents/src/revenueos_agents/breaker.py` (new) with its test; later `agent_worker.py` | Agree with B8 about the new file; wiring after B10 | Counts "bad answer" as "away"; all calls let through after 30 s; tries burnt | no (B8 owns the folder) |
| **A4-08** | App: waiting loop respects `Retry-After` (random part exists), one question per look, key thrown away after 24 h, texts for "busy" | S06a | `apps/web/src/api/live.ts`, `errors.ts` and texts: **inside S06 C6, not beside it** | C6, C10a | Asks before `Retry-After` is over; a write repeated by itself; old key used | no (S06's owner; can go in now if C6 is still open) |
| **A4-09** | Window 1: the splits of §2.8 and all empty packages | Between S05 and S06 | Every file in the table of §2.8, alone, for the time of the window | S05 B13; A4-01 | One route, right, finding or check lost in the move, each planted | no |
| **A4-10** | Autovacuum for `outbox_events`, logging of slow statements without values | With 0007 | In S06b C9's migration; `infra/local` settings with C12b | C9 | A value in the log | no |
| **A4-11** | Optimiser stage 1: report only | S10 | `packages/observability/**` belongs to G9: inside G9 | A4-03, G9 | Suggests something from the right column of §2.7 | no |

---

## 5. Needs the owner or people

- **People:** approving review for changes at roles (app role limits, agent role 10), as for every change of rights.
- **People:** the expected use: customers, people, goals an hour (S10 B13). Until then all load numbers are invented and say so.
- **People:** the ruling on Q-344 (place of mail and calendar); it decides one empty package of window 1.
- **Money:** a staging database large enough for 200 connections; managed Temporal or own server (S10 B6).
- **People:** a quiet hour on this machine, or hosted runners (money), for the load runs.
- **Proposed question, without a number:** the designs S07 (:1092), S08 (:829), S09 (:730) and S10 (:1096) say "no code before the gate of the stage before". The owner now wants parallel building. Proposed reading: code on branches yes, merge and gate in order as before. It should be recorded as a dated section before lane 0 starts for S07 to S10.

---

## 6. The five most important points

1. **The build can go in parallel only after one short window that splits the shared files.** Contract version, `role_catalog.py`, `app.py`, `Makefile` and the CI lists are changed by five to seven stages each. Locks and effect guard are not split; they go one after the other.
2. **A stop must have its own lane.** Today pause and cancel share five connections with every read, and a request may wait 30 seconds for one. The API's login has no limit on the length of a transaction.
3. **Two busy tenants are enough to make a third one wait in the relay** (400 events against 3 in the model). The records say six tenants, or "not affected". One changed ordering fixes it, and closes SR-102.
4. **A second agent worker cannot run today,** so model calls are limited to 4 at once for all customers, and a changeover has a gap. One number, plus a fairness key per tenant.
5. **No Redis, pooler, partitions, streaming or automatic tuning now.** Each has a measured sign above that would change it. What is missing first is a measurement: the only baseline is from S02, and its script no longer fits.

---

**Sources (W, all through search summaries on 2026-12-31):** W1 https://temporal.io/changelog/priority-fairness-generally-available · W2 https://docs.temporal.io/design-patterns/fairness · W3 https://aws.amazon.com/premiumsupport/knowledge-center/rds-mysql-max-connections/ · W4 https://www.pgbouncer.org/config · W5 https://www.postgresql.org/docs/current/ddl-partitioning.html
**Not checked:** real behaviour under load of anything since S03; fairness on the pinned server; RDS Proxy; whether Temporal adds a random part to its repeats; how long the window of A4-09 takes; Python model of the relay order: `the working folder/arch_a4_tmp/fair.py` (order only, no locks, no time).
