# A6: Breakdown, restore, seeing what happens

> **Status: design only, saved on 2026-12-31. Not in force, not signed, not built.** Written by one of six agents that each checked one area. Decisions in it are proposals; which of them count stands in `BUILD_PLAN.md`. Line numbers belong to the versions of that day.

Design only, 2026-12-31. Nothing was run: no test, no database, no Docker. Read: code at `b3a0c0a`, the current designs S05 to S10. "S10:308" means line 308 of the current S10 design; the same for S06, S07, S08.
S10 already settles restore (epochs, outside list, steps R0 to R12), going back to an older release, and secrets. This file refers to it and adds only what is missing or does not fit. New IDs here start with `RO-` (packages) and `BD-` (tests); no question numbers are taken.
(T) = target. (P) = proposal to be measured. "Call" = a person is woken. "List" = looked at on the next working day.

## 1. What exists

| Topic | Where | Enough? |
|---|---|---|
| Database or Temporal away for a while | `relay.py` waits 1, 2, 4 … 60 s; S07 K7-13 (S07:763), S08 K12, S10 N10-12 (S10:911) | Yes |
| Temporal lost for good | Monitor starts missing workflows; `WORKFLOW_VERSIONING.md` §6; S10:553, N10-20, N10-70 | Partly: namespace is fixed in code, time for many goals unknown |
| Database set back in time | S10 §5, §6 | Yes on the server; clients missing |
| Provider outage, unknown result of a send | S07 §7.4, §7.5; S08 §6 | Yes |
| Lost or stolen key | S10 §11.4, N10-55, `SECRET_COMPROMISE.md` planned | Yes, as design |
| Bad release, wrong migration | S10 §7, N10-30 to N10-36 | Yes, as design |
| **Full disk** | Only `docs/roadmap/05_RELIABILITY.md:39`: "Not tested" | **Missing** |
| **Wrong clock** | S07:260 relies on a database clock that never goes back; S10 N10-124 compares clocks only in a restore | **Missing in normal work** |
| **Lost zone** | S10 §10.3, staging column only | Partly: no notice, no runbook |
| Watching a stopped activity or agent worker | `MONITOR_FINDINGS.md` §5 says it is not seen (`monitor.py:380` returns when there is no pending workflow task) | **Missing** |
| Watching the monitor | S10 §12.3 | Partly: contradiction, see §2.5 |
| Is the API reachable from outside? | `/health/live`, `/health/ready` exist (`app.py:451-463`); nobody asks them | **Missing** |
| Alarms | S10 §12.2 (S10:831-847) | Partly: thresholds do not fit the code, no episodes |
| Logs without private text | Each program has a list of allowed fields; two formatters instead of one | Partly |
| Metrics | API counters written as log lines; monitor findings as log lines | Partly |
| Traces | No SDK; `opentelemetry-api` is the only such package allowed (`tests/ci/test_s04_source_checks.py`, S04_SEC_05) | Not needed yet, see §2.4 |
| Audit records | `governance_log`, `event_log`, `policy_decisions`, S09 record chain | Yes |
| Cost of an agent run | `agent_runs`, `model_calls`, `usage_settlements` (migration 0005): tokens, times, amount | Yes in the database; no tool to read it |
| One goal from first word to meeting | Joined by `goal_id` and `causation_id`; `correlation_id` is new per request | Partly: no reader |
| Incident to finding to test to runbook | S10: nothing. Blueprint WF-14 and §17.2 ask for it | **Missing** |

## 2. Decisions

### 2.1 Breakdown table

"Safe side" is the rule for every row: when in doubt nothing leaves the house, and opt-outs, stops, pause and cancel still work if the database works.

| Part | Noticed by | Goes on | Stops | Recovery | Can be lost | Test |
|---|---|---|---|---|---|---|
| **API** | Receiver asks `/health/ready` from outside every 30 s (P) | Running workflows, sends already approved, replies if ingress is separate | Every screen, also stop and pause | Restarted by the platform; a second copy from staging on | Nothing that got an answer | BD-01; N10-68 |
| **PostgreSQL away** | API not ready; relay backoff; fast loop | Screens show "not reachable" | Everything else. Opt-outs too: the ingress answers 503 and the provider repeats (S08 K12) | Waits and goes on by itself | Nothing, if it comes back whole | K7-13, K12, N10-93 |
| **PostgreSQL destroyed** | The same, and no return | Receiver, outside list | All | By hand, R0 to R12 | See §2.3 | N10-13, N10-24 |
| **Temporal away** | Monitor cannot ask; full round incomplete | API, opt-outs, stops, reading | New steps, sends, bookings | Relay and workers retry | Nothing | S03 kill tests; N10-20 |
| **Temporal lost** | `missing_workflow` for many goals | As above | As above | New namespace, monitor starts workflows from PostgreSQL (§2.2) | Nothing, if no wait stands only in Temporal | N10-20, N10-70, BD-02 |
| **Relay** | Oldest due event (§2.5) | API, workflows already running | New goals do not start, events wait | Restart; lease ends after 60 s. One relay only for now (SR-160, S10:1401) | Nothing | S02/S03 kill tests, N10-93 |
| **Workflow worker** | `workflow_task_failing`, `workflow_not_running` | API, sends in progress finish | All goals stand | Restart | Nothing | S03 |
| **Activity or agent worker** | **Nobody today.** New: age of pending activities, pollers of each queue | The rest | Steps of that kind | Restart; the activity runs again | A paid model answer, if killed before it is stored. It is settled as `unknown` | BD-03; S04 kill tests |
| **Sender** | The same new finding; S07 `unknown` | All but sends | Sends | Never sends an `unknown` again; looks up | Nothing | K7-1 to K7-17 |
| **Ingress, inbound worker** | The same; age of the oldest unread message | All but replies | Replies, opt-outs by mail | Provider repeats; fetching (S08) | Nothing inside the time in which the provider repeats | K12, K13 |
| **Journal program** | `journal_late` 60 s | Reading, opt-outs, stops | After 60 s: sends, bookings, tools, model calls | Restart, writes on | Nothing | N10-12, N10-23 |
| **Monitor** | Receiver | Everything | Repairs and alarms | Restart | Alarms of that time | N10-64 |
| **Model provider** | Refusals by reason in `model_calls` | All but planning, reading | New AI steps wait or end by rule | By itself; no second provider without the owner | Money of `unknown` calls stays reserved | S04 tests |
| **Mail provider** | `unknown` and refusals | Drafting, approving, reading | Sends; a tenant stops after three unknown | Look-ups 2, 5, 15, 60 min, then hourly to 24 h, then a person | Nothing; some rows need a person | K7-3 to K7-6 |
| **Calendar** | Refusals, `requested` too long | Mail, goals | Booking, counting | The same look-up scheme | Nothing; a meeting is never counted without the calendar's word | S08 K1 to K14 |
| **Object storage** | `journal_late`; restorable time old | Opt-outs, stops; documents (they are in PostgreSQL, S05 §8.5) | Sends after 60 s | By itself | A disaster in the same minutes can lose the tail | N10-12, N10-65 |
| **Network cut inside** | As for the part that cannot be reached | The side with the database | The other side | By itself; late answers are refused by lease, epoch and `not_after` | Nothing | N10-68 |
| **Browser, phone** | The app itself (S06 §6.3) | Server | Buttons that change something; no queue offline | Asks the server what is true | Unsent text, if the tab is closed | N6-01, N6-30, N6-31, N6-54 |
| **A whole zone** | Receiver outside; `journal_late` | With a database copy in a second zone: all, after the switch. Without: nothing | Until the switch: all | Managed switch; then R1's check that the epoch fits | With a synchronous copy: nothing committed (source for the product: not checked) | Staging only: S10 §10.3 |
| **Bad release** | Errors per release; health; failed first check | Old copies | New copies | Back to N−1 (S10 §7) | Nothing if `schema_compat` allows it | N10-30 to N10-36 |
| **Wrong migration** | Check before opening; catalogue comparison | – | Opening | Forward fix. Restore only if data were destroyed: that costs the time since T | With restore: as §2.3 | N10-30 ff.; BD-04 |
| **Full disk** | **Nobody.** New: free space and unarchived files (§2.6) | Reading may go on | Every write, also opt-outs | By hand: make room, never delete inside `pg_wal` | See §2.6 | BD-05, BD-06 |
| **Wrong clock** | **Nobody.** New: `clock_off` (§2.6) | Reading, stops, opt-outs | Sends and bookings | Set the clock; a person looks at approvals of that time | Nothing; order of events can be wrong | BD-07 |
| **Lost key** (gone, not stolen) | Program cannot start or sign in; signature check fails | What does not need the key | What needs it | New key; the old public key stays in the list by epoch (S10 §5.2) | Whatever only this key could open. **Rule: no backup is openable by one key held in one place** | N10-55, BD-08 |
| **Stolen key** | Record chain, unknown login, a person | After the change: all | Platform stop, change of the key | `SECRET_COMPROMISE.md` | Trust in what happened since; the evidence is kept | N10-55 |

### 2.2 Restore and data sync: the design of S10 stays

Choice: S10's scheme, unchanged in its core. Alternatives: (a) copying continuously to a second database: does not help against a wrong command, which is copied too; may come later against the loss of a zone. (b) Rebuilding PostgreSQL from events: `event_log` does not hold all state, and it is lost with the same database. Cost of the choice: long, and never run. The holes that need a repair on paper:

1. **Temporal's new name cannot be set.** R9 (S10:308) and S10:553 want a new namespace; `temporal_client.py:30` has `NAMESPACE = "default"`, also used at :56 and :122. The file belongs to G11, and G5 (S10:1105), which does R9, does not list G11. *Fix:* namespace comes from the release setting, checked against the epoch at start; G5 needs that part of G11 first. If the setting and epoch do not fit, the worker does not start.
2. **"If only Temporal is lost, only R9 is needed" (S10:555) is too wide.** R9 also contains the second comparison of the catalogue and the reading of the migration login's log; these belong to a restored database. *Fix:* split into R9a (stop workers, new namespace, start workers, monitor starts workflows) and R9b (catalogue, log). Temporal alone lost = R9a. The old workers must be stopped **before** the new name is given, otherwise two sets work.
3. **How long the rebuilding takes is unknown.** The monitor starts workflows one after another, each call up to 10 s (`monitor.py:68`). *Fix:* measure for 100 and 1000 goals (BD-02); only if it misses the target (T: 15 min for the pilot size) start several at a time.
4. **Clients after a restore.** S10 tells the owner what is lost (S10:321) but not the people at the screen.
   - The app asks the server for a key from the gap (S06:397). The restored server does not know it. By S06:400 the app may now say "was not started", because the server *has* answered. That is wrong: the goal may have run and may have sent mail.
   - A goal or approval that somebody saw yesterday is gone without a word. The unsent text of a tab can be sent again; `recovered_touches` protects against a second mail, not against a second goal.
   - *Fix:* `GET /session` gives the current epoch and, for 30 days, the range from–to of the last gap. If the epoch differs from the one the app holds, it empties its memory and shows: "The system was set back. What was done between 14:05 and 14:20 may be missing. Mails may still have gone out." For an unknown key with a time in the gap it says "We don't know", never "not started", and "Send again" asks for a second press with that sentence. Every answer to a change carries the epoch.
   - Event cursors hold a goal and a position (`event_page.py:82`), and positions are used again after a restore. For the browser this is harmless, because all sessions end and memory is emptied. Any other API client later must throw its cursor away when the epoch changes; put this into the contract with the first such client.
5. **Events that wait again.** Correct as designed (S10:552): outbox and inbox go back together. Keep.
6. **One customer alone cannot be set back.** S10 has only the whole database. Choice: not now; a wrong bulk change by one customer is repaired by the operator from a copy restored elsewhere, read only, and written back through the normal commands. Sign to change it: the second such request in a quarter.

### 2.3 Targets, and the drill that measures them

All numbers are targets (T) from `DEPLOYMENT_PROFILES.md` §5 or S10, not promises. The managed service named in S10 uploads its logs every five minutes (source: AWS RDS user guide, "Restoring a DB instance to a specified time"), so 15 minutes is possible there, 1 minute is not without a further part.

| Kind of data | May be lost (T) | How it comes back |
|---|---|---|
| Opt-outs, holds, stops, ended roles and permissions | ≤ 15 s (S10 §5.2); 0 only with the choice in Q-342 | Outside list, R5, R6 |
| Second send, second booking | **0** | Provider's list, or the tenant stays closed (S10 §6.3) |
| Goals, plans, approvals, given roles, permissions | Staging ≤ 24 h, pilot ≤ 15 min | Backup. Approvals are void in any case |
| Replies, calendar facts | 0, if the provider can list them | Fetched in R11 |
| Money of model calls | As the database, plus the provider's bill | By hand; so no real provider before this path exists (S10 §6.3) |
| Record chain | Up to the last hash outside | Outside list |
| Temporal's state | No target: can be built again | Monitor |
| Logs, metrics, traces | May be lost | Not restored |
| Unsent text in a tab | May be lost | – |

| Time | Target | Measured apart |
|---|---|---|
| Only Temporal lost | 30 min (P) | Rebuilding per 100 goals |
| Database, until people can read | Staging 4 h (P), inside the 8 h total | Copying back, replay, checks R3 and R4 |
| Database, until sends are free | Staging 8 h, pilot 4 h (T) | R6, R11 (≥ 300 s), R12 are human or waiting steps: measured one by one |

**The local drill (RO-4).** (1) Throwaway cluster, synthetic data of three sizes, copy with write-ahead files into its own volume. (2) A script writes numbered rows and notes outside, in a file, what got an answer. (3) The cluster is killed and its volume removed. (4) The clock starts at the **kill**, not at the restore command (planted fault of N10-24). (5) Restore to T, check, Temporal emptied. (6) Loss = last number answered outside minus last number found. Duration per step, with the size of the database and "local, no baseline" in the record. (7) Three times; the worst counts. This gives the first number for *our* steps; it says nothing about a managed service.

### 2.4 Observability: which record for what

| Record | For | Truth? | Kept (T) |
|---|---|---|---|
| Rows in PostgreSQL (goals, actions, receipts, settlements) | What happened | **Yes** | By the data map |
| Audit records (`governance_log`, record chain) | Who was allowed what, and who did it | **Yes** | By law and S09 |
| Metrics | How many, how old, how fast; alarms | No, a hint | 30 days (Q-330) |
| Logs | Why a program did something, with IDs | No, a hint | 30 days |
| Traces | Where the time of a slow request went | No, a hint | 7 days (P) |

- **Choice now: database rows, one shared log format, few metrics. OpenTelemetry SDK: not now, but in G9, with spans made by hand and a collector that writes to a file.** Reasons: one machine; every step of a goal has its times in the database; the SDK turns S04_SEC_05 red, so it needs the security reviewer's ruling first; ready-made instrumentation takes over URLs, SQL and header texts that ADR-010 forbids. The names for AI calls (`gen_ai.*`) are still marked "Development" (source: opentelemetry.io, GenAI attribute registry); own names now, mapped later in one place.
  *Sign to change it earlier:* a second machine, or a slow case that the times in the database cannot explain twice in a month.
  *Alternatives:* a hosted service for traces of AI calls: private text would leave the house, and money; Prometheus with Grafana now: three more parts to secure for one machine, and the few numbers fit in one page.
  *If it fails:* records are dropped and counted; no request waits for telemetry (N10-62).
- **One format.** `packages/observability` holds a list of allowed fields with type and longest value, and one formatter for all programs. Foreign library text is withheld everywhere. New fields: `correlation_id`, `causation_id`, `release`, `program`, `duration_ms`, `tokens_in`, `tokens_out`, `charged_minor`, `epoch`. The unsalted hash of the idempotency key goes; a keyed one comes, or none. No tenant, person or goal as a **label of a metric**; in a log line the IDs are allowed.
- **FastAPI:** the argument `telemetry=` asked for by Q-133 (ADR-010 gap 9) is missing at `app.py:311`. Check it against the FastAPI version in the lock (not checked) and close it in RO-7.
- **System events lose the trace.** `activities.py:227-231` writes `trace_id=None`. Because `causation_id` is set, nothing is unfindable. Decision: leave the column empty and use `causation_id`; a trace ID that ends with the request would be a false promise for work that lasts days.

**Tracing one goal.** A read command, `trace goal <tenant> <goal>`, not a new store. It prints one line per step: time, waiting time since the one before, kind, ID, state, reason code, cost. Order: message and proposal (S06) → `goal.accepted` → plan and approval → agent runs → policy decisions → action, dispatch, receipt (S07) → reply, meeting, fact, count (S08). It shows IDs, states, times and amounts, never a text, name or address. It runs with a read-only login inside the tenant context; each use is written to `governance_log`. A step missing in the chain is shown as "gap", not left out.

**Tracing an agent run.** Key: tenant, goal, phase, run number. Shown: agent and version, model, prompt revision, release hash, reserved, started, finished, tokens, outcome, refusal code, charged amount, tool calls, the policy decision of each. This works on today's schema.

### 2.5 Alarms a small team can live with

Faults in S10 §12.2 and §12.3, with the repair:

| Place | Problem | Repair |
|---|---|---|
| S10:838 "oldest event waits 5 min: Call" | The code allows 3600 s (`held_events.py:31`, tied to attempts × (lease + backoff)). A refused event is by rule tried only every 5 min (`RELAY_MAX_BACKOFF_SECONDS = 300`). Events behind a quarantined one wait for ever (D-59) | New measure: oldest event that is **due now and not blocked**. The limit 3600 stays for its own purpose |
| S10:841-842, 60 s, 30 s, 10 s | The monitor runs one round after another with 60 s between (`monitor.py:89`) and up to 10 s per Temporal call. It cannot see 10 s or 30 s | A second, fast loop every 15 s (P): database questions only, no Temporal, own time limit. The full round stays |
| All of §12.2 but one row | The monitor reports each finding again every round (`monitor.py:227`). A quarantined event would call every minute for ever | **One call per cause and episode.** Over after two complete clean rounds; new call only after that. A known parent cause (database away) silences its children |
| S10:855 | The message carries "looked at everything: yes or no", but an incomplete round "is no sign of life". With Temporal away the receiver says "monitor silent" though it lives | Two signals: "alive" from the fast loop, "complete round at …" from the full one. Two sentences for the person. N10-64 (S10:1021) tests the two cases apart |
| S10:840 "three unknown in a tenant: call" | One provider outage calls once per customer, and the system has already stopped by itself | List; one entry per provider |
| S10:837 `journal_late` 60 s: Call | The state is safe; one restart of the program would wake somebody | 60 s list, 5 min call (P; the owner may keep 60 s) |
| "Errors beyond the target" | No target is measured yet (Q-326, Q-327) | List until the baseline exists |

**Calls (nine, not more).** Each text has: one sentence, what still works, first step, runbook, when it is over.

| # | Call | First step |
|---|---|---|
| 1 | A protection was broken: sent twice, without a right, after a settled opt-out; a row of a foreign tenant; record chain broken; rights differ; the database has gone back in time | Press the platform stop, then read. `TENANT_ISOLATION_INCIDENT` or `SECRET_COMPROMISE` |
| 2 | An opt-out or stop is held up (30 s) | See who holds it; end that session (rule: Q-316) |
| 3 | The API is not reachable from outside for 2 min (P) | Is it the entrance, the API or the database? |
| 4 | The database is away or due events do not move for 5 min | `STUCK_QUEUE` |
| 5 | All sends have waited for 5 min: the outside list stands still, or the clock is wrong | Restart the program, look at the storage; or `CLOCK_OFF` |
| 6 | Monitor silent for 5 min | `MONITOR_SILENT` |
| 7 | Disk: less than 10 % free, or unarchived files grow for 15 min (P) | `DISK_FULL` (new) |
| 8 | Whole monthly limit used, or more charged than reserved overall | Look whether a loop runs; do not raise the limit |
| 9 | Nobody can sign in | `PROVIDER_OUTAGE` |

List: everything else, among them quarantined events, `cost_overrun` of a goal, `clock_off` under 5 s, `requires_human`, half the limit, certificate in 14 days, a request of a person near its date, a missing worker of one kind when nothing is due. **Rule:** a call that needed no action twice in a month becomes a list entry or is repaired. Until B10 there is no phone: a call is a line in a file, and no text says that somebody is woken.

### 2.6 Full disk, clock, zone

**Disk.** With archiving on, PostgreSQL keeps every write-ahead file until it has been archived; if that fails for long, `pg_wal` grows until the file system is full and the server stops with PANIC (source: PostgreSQL documentation, "Continuous Archiving", through a search result; the page itself could not be opened here). S10 §5.3 brings such archiving, so a fault of the outside storage can stop the database some time later, and then opt-outs fail as well.
Choice: watch free space and the age of the oldest unarchived file; `pg_wal` on its own volume; logs limited (they are, 10 MB × 3); from 10 % free on, new goals and research are refused with 503 while opt-outs, stops and settlements go on; a 1 GB ballast file (P) that a person may delete to be able to start. Alternatives: throwing files away when the archive fails: a hole in the backup nobody notices; a bigger disk only: later, not never. Cost: one finding, one refusal, one runbook. Fails safe: if the free space cannot be read, that is a finding, not "all well".

**Clock.** The fast loop compares the database's time with its own and with the time in the receiver's answer. Difference over 2 s: list. Over 5 s, or the database's clock is behind the newest `created_at`: sends and bookings wait, as with `journal_stale`; that is a list entry, and call 5 if it lasts 5 min. Opt-outs and stops never wait. Alternative: trusting the platform's time service: right in the cloud, but then nobody notices when it is wrong. Values are proposals.

**Zone.** Not now locally: one machine has no zones. In staging a database copy in a second zone, if the owner pays; the switch is a drill of S10 §10.3. The receiver must not stand in the same zone or account (S10 §12.3 says so already).

### 2.7 From an incident to a better system

Choice: files in the repository, checked by CI. Alternatives: a ticket service: money and another place for private text; only the chat: gone after a week.

1. **Record** (`docs/process/incidents/INC-YYYY-NNN.md`): severity, who leads, timeline from database rows, effect (tenants as numbers, not names), what was done, what the alarm said. No names, addresses, texts. First step is always to secure evidence, then repair.
2. **Severity:** 1 = protection broken or data of another tenant; 2 = nobody can work or stops do not work; 3 = one part or one customer; 4 = near miss.
3. **Finding:** cause, why it was not noticed earlier, which rule was missing. Without blame.
4. **Test first:** a test that fails with the fault, put in as a planted fault, then the repair.
5. **Runbook** changed, and tried by another agent or person than the author.
6. Closed only if finding, test and runbook are linked. `check_incidents.py` refuses a closed file without them, and "open" longer than 30 days for severity 1 and 2 (T).

Legal reporting times (`docs/roadmap/01_RESEARCH.md:118-122`) are for the lawyer; the template has a line "Must somebody be told? Decided by, when". Every failed drill counts as severity 4 and takes the same way.

### 2.8 What of S10 can be proven locally now

S10:1096 says "no code before the S09 gate", and that gate needs the outside tester. For the contracts (G3, G5, G6) this is right. For pieces in new paths that touch no contract it only loses time. **Proposed question:** may such preparation be built now, without counting as stage S10 and without a claim "passed"? Until answered, the packages below are marked "can start now" in the sense of no technical dependency.

Order: **1.** RO-1, RO-5, RO-6 (pure code, no machine time). **2.** RO-2, RO-3, RO-4. **3.** After S05: RO-7, RO-8, RO-11. **4.** G6. **5.** After S07 and S08: G3, then G5 (with the namespace part of G11), RO-10. Only in staging: managed restore, zone, forced switch, real phone, baseline.

## 3. Real situations

| # | What happens | What the system does | What the person sees | Test |
|---|---|---|---|---|
| 1 | A manager confirms a goal; the train enters a tunnel; the answer is lost | One goal exists. The app asks under the same key | "We don't know yet", then the goal | N6-30, N6-31 |
| 2 | The same, and in that hour the database is set back | The server does not know the key; the time lies in the gap | "The system was set back … Mails may still have gone out", not "not started" | **BD-09** |
| 3 | A recipient clicks "unsubscribe"; 10 seconds later the database is destroyed | Outside list usually has it; at worst the last 15 s are gone, and the tenant's range is reported (Q-342) | Owner: length of the tail | N10-13, S10 §6.2 |
| 4 | The mail provider is away at 02:00 for three hours | Results `unknown`, look-ups, tenants stop sending by themselves | Nobody is woken; in the morning one list entry | K7-3 to K7-6, **BD-10** |
| 5 | The agent worker dies on Friday evening | New finding: pending activities get older, no poller on the queue | List entry; a call only if due work stands for 5 min | **BD-03** |
| 6 | The outside storage refuses writes; write-ahead files pile up | After 60 s sends wait; after 15 min of growth a call; at 10 % free no new goals, opt-outs go on | "New goals are not possible for the moment"; `DISK_FULL` | **BD-05, BD-06** |
| 7 | An attacker with a stolen program login deletes or changes audit rows | The chain and the number outside no longer fit; call 1 within one full round; platform stop; evidence copied before repair | "Sending is stopped for safety" | S09 chain tests, N10-63 |
| 8 | Somebody hammers the API with wrong tokens to hide another attack in the noise | Refusals counted per reason, not one log line per request without limit; one episode, one entry | Nothing for others | **BD-11**; limiter G7 |
| 9 | A release has an error in one step | Goals stand with `workflow_task_failing`; back to N−1 | Goals go on, none twice | N10-30 ff. |
| 10 | The host's clock jumps back an hour after a pause of the machine | `clock_off`; sends wait; stops and opt-outs work | "Sends wait: clock" for the operator | **BD-07** |
| 11 | "Why was this company written to?" asks a customer | `trace goal`: approval, right, policy decision, dispatch, receipt | Answer with times and IDs, without texts | **BD-12** |
| 12 | The bill for AI is higher than expected | `trace run` for the dearest runs; reserved against charged | Sum per goal and agent | **BD-13** |
| 13 | An old copy of the database is started by mistake | Epoch does not fit; no program connects; provider refuses its keys | Nothing | N10-21 |

## 4. Work packages

The paths of RO-1 to RO-5 are **cut out of** G9, G4 and G3; those packages lose them. Nothing here touches a path of S05's B5 to B13. The shared files `pyproject.toml`, `uv.lock`, `Makefile`, `tests/ci/check_imports.py` are changed only in one common integration step after B13.

| ID | What | Stage | Owned paths | Depends on | Tests and planted faults | Now, without S05? |
|---|---|---|---|---|---|---|
| **RO-1** | List of fields, one formatter, alarm catalogue as data, episode logic (pure functions) | S10 (part of G9) | `packages/observability/**` | – | Marked texts, addresses and keys in each input; foreign logger; 100 rounds with one fault = one call. Faults: unknown field passes; over after one clean round; child not silenced | **Yes** |
| **RO-2** | Receiver: signs of life, health question, numbers and hashes of the outside list, call into a file | S10 (part of G9, second place of G3) | `infra/observability/receiver/**` | RO-1 | BD-01; N10-64 in two cases; lower number, other hash. Faults: "alive" at the start of the round counts as complete; receiver silent about its own restart | **Yes** |
| **RO-3** | `trace goal`, `trace run`, read only | S10, useful from S05 on | `infra/observability/trace/**` | Schema 0005; S07 and S08 parts later | BD-12, BD-13; other tenant sees nothing; a missing step is a "gap"; no text in the output. Faults: query without tenant context; gap left out | **Yes** (first part). Test run needs a free machine |
| **RO-4** | Restore rehearsal zero on today's schema, with time and loss | S10 (first part of G4) | `infra/restore/rehearsal/**`, `tests/restore/**` | – | §2.3 drill, BD-02. Faults: clock starts at the command; one table left out; checks that delete first | **Yes, write.** Run when the machine is free |
| **RO-5** | Library for the outside list's files: format, signature, chain, keys by epoch, check. No database, no network | S10 (part of G3) | `packages/journal/**` | S10 §5.2 | Changed byte, missing file, same number twice, old key for a new epoch, crash in the middle. Fault: hash without the number | **Yes** |
| **RO-6** | Incident template, severity, CI check | S10 | `docs/process/incidents/**`, `tests/ci/check_incidents.py` | – | Closed file without test or runbook is refused; address in the text is refused. Fault: check reads no file and says "passed" | **Yes** |
| **RO-7** | Wiring: fast loop, due events, pending activities and pollers, disk, clock, shared formatter in all programs, FastAPI telemetry off | S10 (rest of G9) | `monitor.py`, both `jsonlog.py`, `metrics.py`, start of `app.py` | B10; later owners of `monitor.py`: S07 E9, S08 D9, S09 F8 come first or agree | BD-03, BD-07, BD-10, BD-11, N10-63. Fault: a question that failed counts as "nothing found" | No |
| **RO-8** | Breakdown tests | S10 | `tests/breakdown/**` | RO-4, RO-7 | BD-03, BD-05 to BD-07. Fault: opt-out refused at 10 % free | Write yes, run no |
| **RO-9** | OpenTelemetry SDK, hand-made spans, collector to a file | S10 (part of G9) | `infra/observability/collector/**` | Ruling on S04_SEC_05; RO-7 | N10-60 to N10-62 | No |
| **RO-10** | Clients after a restore (§2.2 no. 4) | S06 and S10, with 0012 | None of its own: change requests to the owners of S06's app state and of `GET /session` | G3, S06 | BD-09; unknown key outside the gap still says "not started" | No |
| **RO-11** | Runbooks `STUCK_QUEUE`, `MONITOR_SILENT`, `DISK_FULL`, `CLOCK_OFF`, `BACKUP_RESTORE` (first text) | S10 (part of G13) | These five files in `docs/runbooks/` | B13 has let go of `docs/runbooks/**` | Drilled by another agent on a planted fault | No |

**New tests.** BD-01 API gone, entrance gone, database gone: the right one of three calls. BD-02 all workflows gone with 100 and 1000 goals: time, none twice. BD-03 each kind of worker stopped alone. BD-04 a migration that deletes a column by mistake: found before opening. BD-05 archive refuses writes. BD-06 full disk in a small volume: opt-out still possible at 10 %, no lost answer at 0 %. BD-07 clock ±1 h, slow drift. BD-08 key gone: which backups can still be opened. BD-09 unknown key inside and outside the gap. BD-10 provider away with 20 tenants: one entry. BD-11 flood of refused requests: bounded log. BD-12, BD-13 traces complete.

A Python package has to be a member of the workspace to be imported everywhere (`pyproject.toml:26`). Until the integration step RO-1 and RO-5 keep their tests beside them and are run with their own path.

## 5. Needs the owner or people

- People: second person for drills and restores (B9, Q-323); who is called, which phone (B10, Q-329).
- Money: backup account, region, second zone, managed Temporal (B1 to B6, Q-322); target and keeping time of telemetry (B11, Q-330).
- Legal: lost tail of opt-outs (Q-342), reporting times after an incident, keeping logs 30 or 180 days (Q-324, Q-325, Q-245).
- Later decision: load and times to promise (Q-326, Q-327); a provider test account with complete lists (B16).
- Proposed questions, without number: (a) may preparation in new paths start before the S09 gate; (b) `journal_late`: call after 60 s or 5 min; (c) three unknown in a tenant: call or list; (d) values for disk and clock; (e) may the OpenTelemetry SDK come in, against S04_SEC_05 (security reviewer).

## 6. The five most important points

1. **The restore design holds on the server, but people at the screen would be told something wrong.** After a restore the app can say "was not started" about a goal that ran and may have sent mail. Epoch and gap must reach the client.
2. **A full disk and a wrong clock are in no design.** The archiving that S10 adds can itself fill the disk and then stop opt-outs too.
3. **The alarms of S10 do not fit the code.** A 60 s round cannot see 10 s or 30 s, "5 minutes waiting" calls for ever behind a quarantined event, and nothing says that one fault calls once. Nine calls, one per episode.
4. **A dead agent, activity or sender worker and an unreachable API are noticed by nobody today.**
5. **The truth is in the database: a small read-only `trace` command gives the whole way of a goal and the cost of a run now.** The OpenTelemetry SDK can wait. The first restore rehearsal on today's schema has never been done and is the most useful thing to run as soon as the machine is free.
