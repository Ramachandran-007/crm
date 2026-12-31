# Revenue OS: S10 design, operations and hosting (draft v0.3)

- **Date:** 2026-12-31. **Status:** draft, design only. No code, no cloud account, nothing provisioned, no paid service. v0.2 answers the review `REVIEW_S10.md` (J-01 to J-15), appendix A; the reviewer said yes to it with conditions. **v0.3 brings these conditions in (P-01 to P-06, P-09 to P-12);** appendix B. The old versions are kept beside this file. **The changed lines of v0.3 have not been reviewed.**
- **Belongs to it:** `S10_DECISIONS.md` (Q-317 to Q-343). § numbers refer to this file unless another is named.
- **Rests on:** blueprint §3.3, §4, §11.6, §13, §16.2 (row S10), §16.5 (H6), §17, §21, OPEN-03, OPEN-04; `DEPLOYMENT_PROFILES.md`; `THREAT_MODEL.md` B12, B13; ADR-010; the roadmap files 02, 03, 05, 07, 08; the drafts S05 to S09.
- **Marks:** (C) read in the code or documents at `4007ba7`; (B) blueprint; (R) roadmap; (S4) to (S9) drafts; (U) untried, nobody has run it; (search) seen only as the summary of a web search, page not opened; (unchecked) from general knowledge. (T) tried by the reviewer on a throwaway PostgreSQL 17.12, not by me. **I ran nothing for this design,** no database and no stack.

## 1. Goal, and what is not in it

Blueprint row S10: "Terraform, ECS staging, backups/PITR, secrets rotation, OTel, alerting, load/chaos, rollback, SBOM". Deliverable: "deployable staging release candidate". **Exit: "Restore and rollback drills pass; SLO baseline measured".**

**This exit cannot be reached on our computers.** `AGENTS.md` allows no cloud provisioning, and only the owner can change that (Q-318). So S10 has two parts (Q-319):

- **S10a, rehearsal on local throwaway stacks.** Everything that can be built and broken with invented data. **S10a passes no gate and is never called staging.** Its result is "rehearsed".
- **S10b, the staging environment.** Needs the owner's account, money and people (§3). Only here the exit can be met.

| Not in S10 | Why | When |
|---|---|---|
| Production, a pilot, real people's data, real mail or calendar | `AGENTS.md`; G5 | S11, H5, H7 |
| The admin plane, support access for customers | Q-303 of S09. S10 builds only emergency access to the database (§11.4) | Own stage, before H6 is signed |
| A second region, automatic failover between regions | Residency is open (OPEN-03) | With a contract |
| A separate installation per customer | OPEN-09 | S12 |
| More than one copy of a worker as a performance goal | No load model yet (Q-326). Two copies run in the drills only to show that it is safe | After the first measurement |

## 2. The design in short

**All seven points are proposals** (Q-331 to Q-336); nobody has decided them.

1. **A restore is treated as an accident that goes on.** The database comes back closed, not open. It opens step by step, and a person gives the last step (§6).
2. **A database knows the last file of a list that lies outside it.** If it does not, it is an old one, and nothing goes out from it (§5.1). Sends, bookings, tools and model calls ask for a fresh mark of this comparison; opt-outs and stops never do.
3. **What takes away a right or protects a person is also written outside the database,** within seconds: opt-outs, stops, suspensions, ends of roles, erasures (§5.2). After a restore the whole list is applied again, by ID. **What gives a right is never applied again;** a person must give it anew. Nothing is erased again before a person has seen what.
4. **Every approval from before the restore is void,** and everybody who may have been written to counts as written to (§6.3). All open goals come back paused. Nothing is sent twice, at the price that some messages are never sent.
5. **After a restore Temporal is emptied, never repaired.** The workflows start again from PostgreSQL. So Temporal needs no backup that fits to ours (§6.4, §9).
6. **Going back with a migration does not work today,** because our programs refuse a newer database on purpose. A small, checked rule makes it possible (§7).
7. **A number measured on our computer is a local number.** It becomes neither an SLO nor a baseline (§10).

**Rules**

- A backup counts only when it was restored and checked. "The job was green" is no proof (B §13.5).
- No step of a restore or a deployment is done only by hand and memory: each is a command that can run twice.
- No program gets a right that lets it release a restored database, a stop or a deployment.
- The person who wrote a runbook is not the person who drills it (B §21).
- If something is unclear after a restore, the system stays closed.

## 3. What only the owner can supply (part b)

Nothing of this exists. Without a line of this table the row named beside it stays BLOCKED, never passed.

| No. | What | For | Cost |
|---|---|---|---|
| **B1** | A written change of `AGENTS.md`: a staging account may exist, for what, until when, up to which amount. Before it: the signed gates S05 to S09, S09 with its outside tester | All of S10b | None |
| **B2** | Two cloud accounts in the owner's name: one for staging, one only for backups and records that nobody can overwrite. The main login with a hardware key stays with the owner. Payment method | G2, G4, G12 | Accounts: unknown. Running cost: next lines and §3.1 |
| **B3** | An upper limit per month, and who gets the alarm at half and at the limit | G12 | The owner sets it (Q-320) |
| **B4** | The region (OPEN-03, Q-301, Q-321) | G2, G12 | Prices differ by region: unknown |
| **B5** | A domain name of the owner's, and the right to set its records | Edge, certificate, sign-in | Unknown |
| **B6** | The Temporal decision, and the contract if it is the managed service (OPEN-04, Q-322) | G11 | §3.1 |
| **B7** | A test account at a real identity provider, with a second factor | Sign-in in staging (S09 has only a fake) | Unknown |
| **B8** | On GitHub: an environment `staging` with a person who must approve, trust between GitHub and the account without a stored key, minutes for the runs | Deployment, signing | Unknown |
| **B9** | **A second person** who is not the owner and not an agent: approves deployments and restores with the owner, runs the runbooks, takes part in emergency access | Every drill of the exit; Q-317, Q-323 | Unknown |
| **B10** | Who is called at night, on which phone, and who if that person does not answer | Alerting; B §13.4 asks for it before any promise | Unknown |
| **B11** | Where logs, metrics and traces go, how long they stay and who may read them (Q-330) | G9 in staging | Unknown |
| **B12** | A lawyer for Q-324 (deleted people in backups) and Q-325 (the outside list) | Real data. Not needed for S10 with invented data | Unknown |
| **B13** | How much use is expected, and which times are promised (Q-326, Q-327) | The words "baseline" and "SLO" | None |
| **B14** | An outside penetration tester for the running staging. It can be the person from S09 (Q-292); it is a second test | H6, not the exit row of S10 | Unknown |
| **B15** | The two people who sign H6: "Security + SRE" (B §16.5). An agent cannot sign | H6 | Unknown |
| **B16** | A provider's test account for mail and calendar (Q-124) | The comparison after a restore against a real provider's list. Until then only the fakes | Unknown |

### 3.1 Prices that I could find

All from summaries of web searches on 2026-12-31. **I could not open the pages** (the network of this session does not allow the hosts), so every number must be looked up again before a decision. They are list prices for US East or without a region.

| Item | Number | Source |
|---|---|---|
| Managed Temporal, pay as you go | No base fee; 50 US dollars per million actions | `https://temporal.io/pricing` (search) |
| Managed Temporal, "Business" | From 500 US dollars a month, 2.5 million actions included | the same (search) |
| Managed Temporal, older plan "Essentials" | 100 US dollars a month; **sources disagree whether it still exists** | `https://temporal.io/blog/temporal-cloud-pricing-update-2024`; a third-party page says it ended in September 2026 (search) |
| NAT gateway | 0.045 US dollars an hour, and 0.045 per GB. That is about 33 dollars a month for one without traffic (my multiplication, 730 hours) | `https://aws.amazon.com/network-firewall/pricing/` (search) |
| Two small containers (0.25 processor, 0.5 GB) all month | 17.77 US dollars, an example of AWS, not a unit price | `https://docs.aws.amazon.com/solutions/latest/distributed-load-testing-on-aws/cost.html` (search) |
| Load balancer, small use, a month | 19.00 US dollars, an example | `https://docs.aws.amazon.com/solutions/latest/dynamic-object-and-rule-extensions-for-aws-network-firewall/cost.html` (search) |
| Web firewall, one list and six rule groups, a month | 15.00 US dollars, an example | `https://docs.aws.amazon.com/solutions/latest/prebid-server-deployment-on-aws/cost1.html` (search) |
| Database, keys, secrets, storage, logs, traffic, alarm service, penetration test, second person | **unknown** | none found |

**The sum is unknown.** I give none, because the largest items are missing. What we can measure without money is the *use*: G11 counts the Temporal actions per goal, G10 the size of the database and of the logs. With these the owner can fill the provider's own calculator.

## 4. What exists, and what is missing

| Topic | Today (C unless marked) | S10 |
|---|---|---|
| Images | None. No file in the repository builds one; the programs run from the source folder | §8 |
| List of parts (SBOM) | `make sbom` lists the Python packages from `uv.lock`. **Not in it:** the operating system of an image, the packages of the browser app (S6), the 370 Rust packages inside `temporalio` (S03-SEC-66) | §8 |
| Terraform | None. The tool is not installed here | §8.3 |
| Backups | None. `upgrade-local.sh` saves a copy of the owner's database before an upgrade, without an end date | §5.3 |
| Restore | One command in `S04_LOCAL_UPGRADE.md`, "Going back". Nothing notices afterwards that the database is old. **It deletes the present database before it looks at the copy** (J-12, T); the author of that guide works on it now, not this design | §6 |
| **Programs on a newer database** | **Half of them refuse** (T). `SUPPORTED_SCHEMA_REVISIONS = {"0005"}` makes the API "not ready"; relay and activity worker stop with `role differs from the catalog`. **Monitor and agent worker start:** their own rights did not change, and neither looks at the schema number | §7 |
| **Rights steps** | `s02-`, `s03-`, `s04-operator.sh`, and `lock-rights` of SR-153 (S4, not merged) run **as the superuser over the socket of the container.** A managed database has neither | §5.4 |
| Profiles | Every program but the API refuses all profiles except `local` and `test`; the programs accept only a Temporal on this computer, and `revenueos-web` only listens to it (S6) | §11.1 |
| One process with two logins | The relay holds the relay login and the app login (SR-83, S02-SEC-58) | §11.2 |
| Activity worker | Uses the app login (Q-178, S03-SEC-58) | §11.2 |
| Rate limiter, entry server | Neither. S06 brings a first entry server for this computer, and with it the three upload tests (S01-SEC-80; Q-194, Q-224) | §11.3 |
| Logs | One JSON formatter with a list of allowed fields; ADR-010 names 11 gaps that must be closed before a log leaves the machine | §12.1 |
| Traces, metrics | None. FastAPI brings the interface; nothing sends (ADR-010, gap 9) | §12.1 |
| Alerts | The monitor writes one JSON line per finding. **Nobody watches the monitor** (S03 design §8, S03-SEC-61) | §12.2, §12.3 |
| Passwords | `make rotate-local-passwords`, only for this computer (SR-22) | §11.4 |
| Speed | "No speed measurement was made in S04" (S04 gate). `tests/perf/baseline.py` exists | §10 |
| Runbooks | Five of the blueprint's topics exist in part; none has been drilled by a second person | §13 |

## 5. Before anything can break: identity, outside list, backups, rights

### 5.1 The database knows that it was restored (Q-335)

A restored database looks exactly like the old one. A program that finds it at the usual address would simply go on, with the state of yesterday. There are three locks against it; the second one decides.

**1. Quick look: three facts about the cluster.** Table `database_epochs` (no tenant, insert only, only the migration login writes): `no`, `kind` (`installed`, `restored`, `moved`), system identifier, timeline, number (OID) of the database, `by_name`, `reason`, `at`. The newest row must fit to the cluster that answers.

- Every program checks this at its start **and at each new database connection.** No fit: refusal `database_not_released`, exit 3; the API answers 503, and the monitor starts nothing.
- **It also refuses while `pg_is_in_recovery()` is true** (J-09). The timeline is read with `pg_walfile_name(pg_current_wal_lsn())`, which gives an error during a recovery; `pg_control_checkpoint()` would still show the old one, and a connection opened then could write after the recovery had ended (T).
- A login without rights may read all three (T, plain PostgreSQL; RDS is open).

**2. The comparison that decides: does the database know the last file of the outside list?** (J-01) The list (§5.2) is a row of numbered files. The database has a row for each in `journal_files`: `(epoch, no)`, `sha256`, `at`, `state` (`announced`, `written`). An old database does not know the newest file, whatever way it came back.

| Way back (T) | Three facts | Last file known? |
|---|---|---|
| Recovery to a point in time; dump into a new cluster; dump with `--create`, as in the S04 guide | Do not fit | No |
| **Base backup started without the signal file; old copy of the whole disk** | **Fit** | No |
| **Dump loaded over the existing database, without `--create`** | **Fit** | No |

The write position (LSN), which v0.1 used, is dropped: it only grows and proves nothing (T).

**Announce first, then write.** In one transaction the journal program stores the new entries and the row of the file, with its hash, as `announced`. Only then it writes the file outside, and then sets `written`. So after a crash between the two (K10-1) the database knows the file by number and hash, and no exception is needed. The reviewer tried it on a model: killed at 7 points, 105 of 105 rounds right; an old copy noticed in 16 of 16 (T).

- **The announcement keeps the exact bytes of the file, with the signature,** in `journal_files.content`; `written` clears them (P-03). Otherwise a source row that is changed or erased in between, or a new key, would give another hash, and file n could never be written again (T). Without `content` a row cannot be `announced`, with it not `written` (CHECK).
- **Never more than one file is announced.** The next one waits until this one is `written`.
- **A file outside is never overwritten.** If number n is there with another hash, that is "gone back", not a reason to write.
- **First on the disk, then `written`** (P-12): the file and its folder with `fsync`; in staging the storage's answer that it is stored. Otherwise a power cut takes the file away, and a healthy database looks like an old one.

| Newest row in the database | Last file outside | Then |
|---|---|---|
| n, `written` | n, same hash | Fits |
| n, `announced` | n, same hash | Fits; becomes `written` |
| n, `announced` | n−1, same hash as our row n−1 | Fits; file n is written now, from `content`. Also after a restore |
| Anything else | | **Gone back,** or somebody has cut or forged the list. `gone_back_at` is set |
| Any | Cannot be read | No answer. The mark grows old; nothing else is claimed |

**One round at a time** (P-01). Two journal programs at once, as in an update or a restart, called a healthy database "gone back" in up to 8 of 12 tries, and nobody can take that back (T). So:

- **The program first locks the row of the newest epoch in `journal_head`, `FOR UPDATE NOWAIT`, on a connection of its own, before it reads anything, and holds it to the end of the round.** Not free: it skips the round. With one lock over the whole round: 0 of 24 (T). It is a row and not an advisory lock, because the auditor login has none. No other program may lock this row, no foreign key points to it, and the plain reads of D1 do not wait for it.
- Announcing and `written` are commits on a second connection. **The mark and `gone_back_at` are written only on the first one, in the transaction that holds the lock.** If the lock was lost, this write fails too, and nothing is claimed (my addition, U).
- `gone_back_at` is set only after a **second full look,** in the same round, with the same result.
- The calls outwards have a limit of 10 seconds together, less than the login's limit for an idle transaction. A program that hangs loses the lock; meanwhile the mark grows old, and the monitor calls.
- *What this does not cover:* two **databases,** a copy and the original. If the copy fits and writes first, the original is the one that is closed when it comes back (T, 8 of 8). One of them must be; a person decides which.

**3. The mark: no fresh comparison, no effect** (J-02). An old copy would otherwise send an approved mail within a second, long before anybody looks. Table `journal_head`, one row per epoch: `epoch`, `file_no`, `sha256`, `seen_at`, `gone_back_at`. The journal program sets `seen_at` after each round in which list and database fit; a trigger takes the database's clock.

- **Sends, bookings, tools and model calls wait** if the row of the newest epoch is missing, if `seen_at` is older than 60 seconds or in the future, or if `gone_back_at` is set. Reason `journal_stale`. **It does not wait for the second place** (§5.2); that one calls by itself. D1 checks it for dispatches, `lock_goal_for_effect` for the rest, in the statement after the locks. It is a plain read and takes no lock.
- **It is a wait, like a pressed stop, at the same place in the rules (S7 §6, rule 11).** It ends nothing by itself: D1 refuses, T1 is rolled back, the action stays `authorized`. The denies before it still count.
- **It never holds up:** opt-out, suppression, hold; pressing a stop, pause, cancel; ending a role, a session or a person; withdrawing or rejecting an approval; **storing the result or receipt of a call that had started (T2), looking one up, settling money, deadlines;** signing in, reading, taking in webhooks, recording refusals.
- **Every refusal means no** (P-02). Today `run_tool` knows two reasons and lets the tool run at any other (T, code of `4007ba7`). The gateway gets one fact, "refused, with this reason", and no reason it does not know can become a yes. This is a condition for S07's stops too, and it is built early, at the start of S05, by the author of SR-153.
  - The new values of `NotAllowedReason`: **`stop_engaged`** (S07) and **`journal_stale`** (S10). Not `stopped`: `RunOutcome` has that word already, for a call that was stopped.
  - **`_effect` passes over exactly three reasons, `held`, `stop_engaged`, `journal_stale`, and only for a deadline and the end of a budget pause.** Never over `tenant_not_active` (D-54) or `goal_not_found`. If several hold, the guard names the one that may not be passed over first; otherwise a stop would hide a suspension.
- **A wait costs nothing** (P-09). For `journal_stale` no refusal is recorded, so a paid answer of the model stays good and the tool runs later. The goal looks again after 60 seconds, not after `read_interval_ms` (an hour). That changes the workflow, so it goes the way of `WORKFLOW_VERSIONING.md`.
- An old copy brings an old mark, so nothing goes out before the comparison was made, and then it does not fit. (T, with a model: without the mark the send went in, with it it was refused.)
- `gone_back_at` can be set but not taken back. The way on is the restore (§6), which writes a new epoch.
- **Rights:** the login of the journal program may update this row; app, agent, sender and monitor may read it. For the owner's review.
- **Limit:** a copy that is started within 60 seconds after it was taken still passes. **Price:** if the outside storage is away for more than 60 seconds, nothing is sent and no model is asked, until it is back. And every stack that sends needs the journal program running.

### 5.2 The outside list, "journal" (Q-332, Q-325, Q-342)

**What goes in: everything that takes away a right or protects somebody.**

| Entry | From | Content beside the usual |
|---|---|---|
| Opt-out, suppression, hold, end of a permission | S07, S08 | Tenant, hash of the address, kind |
| Stop pressed: tenant, connector, platform | S07 | Number, scope |
| Suspension of a tenant | S04 | Tenant. **Today it leaves no row of its own** (C), so 0012 adds `tenant_status_changes`, insert only, filled by a trigger on `tenants`, **only if `status` really changes.** 0012 itself writes one row for each tenant that is suspended then (P-06). Only suspensions become entries |
| End of a role, of a person; connection closed | S09 | IDs |
| Webhook key or connector withdrawn | S08 | IDs |
| Request of a person taken in; erasure order and its rows | S09 | Order, table, row ID; **for a contact also the hash of the address,** so that the import refuses it (J-06) |
| Rule that shortens a period (J-06) | S09 | Class, days |
| Start of a send or booking | S07, S08 | Action, `operation_key`, hash of the address, goal |
| Last hash of the record chain | S09 | Number, hash |

Every entry has `epoch` and `entry_no`, and `source` and `source_id` (table and row). The database notes them in `journal_entries (source, source_id, epoch, entry_no, file_no)`. **A row that a restore writes from an entry is noted under the number of that first entry and gets no new one.** So one fact has one entry for ever, and a second restore presses a stop once, not twice.

**Not in the list, on purpose:** pause, cancel and end of a goal. Instead all open goals come back paused (§6.3). **What never goes in:** names, addresses, texts, and everything that *gives* a right: approvals, roles, releases of stops, permissions, longer periods for keeping data. Its loss is an annoyance; giving it back without a person would be a danger.

**So that nothing is forgotten:** the file with the erasure class of every table (S9 §9.2) gets one more column: "in the list" or "not, because …". A table without it stops the build.

**How.** The command `revenueos-audit` of S09 already reads the record tables with its own login (`revenueos_auditor`) and writes the last hash into a file outside. S10 gives it a second, faster task, every 15 seconds (U):

1. Take the lock of the round and compare (§5.1). No fit: write nothing. While the database is not released (no fitting epoch), write nothing either.
2. Look for new rows: **rows that have no entry yet,** never "numbers above the last one" and never by time (J-04).
3. Announce, write, set `written`. Each file: epoch, number, time, hash of the file before it, the entries. It appears under its final name only when it is whole.
4. **At least one file a minute, also an empty one.** Otherwise nobody can tell "nothing happened" from "nobody wrote".
5. Set the mark, which ends the round. Then tell the second place number, hash and time of the last file.

**Against cutting and forging** (J-03). A chain of hashes alone shows only a file missing in the middle. Cutting off the end, leaving out one opt-out and computing everything again, or adding an invented erasure order was not noticed (T).

- **Every file is signed.** Only the journal program has the private key. The restore command gets the public one, from the file of the release (§7.5).
- **The second place** is the receiver of the monitor's sign of life (§12.3). The restore demands that the list reaches its number. The journal program can take nothing back there. Rules (P-05):
  - It **keeps the notes of the last 30 days,** not only the highest. A taken-over program could send one huge number and so spoil every later restore; with the notes a person can judge, and writes down which one counts.
  - **The same number with another hash, or a lower number: call at once.** Two databases are writing. The same number with the same hash is only a repeat.
  - It calls if nothing comes for 5 minutes.
- **A taken-over journal program can still lie from then on.** So nothing in the list erases anything before a person has agreed (§6.1, R6).

| Who | (a) One computer | (b) Staging |
|---|---|---|
| Writes new files | Journal program | Identity of the journal program: add only |
| Reads | Restore command, monitor (numbers and times only) | The same, each with its own identity |
| Changes or deletes | **Everybody with this account. So here this is only rehearsed** | Nobody, not even the writer. Files end by age, later than the oldest backup. Second account (B2) |
| Second place | A second small program | Outside the account, B10 |

**No new login, but more reading rights** for the auditor role, and the writing of its three `journal_` tables, with the lock on the row of `journal_head`. They need the owner's review, as in S09 (Q-293).

**Honest limits**

1. **The list is late by up to about 15 seconds, so its end is always a hole** (§6.3). **An opt-out that was confirmed in these seconds can be lost for good,** if the database is lost in the same moment, and nobody can fetch one that was pressed on our own screen. Whether that is acceptable is a question for the owner and a lawyer: **Q-342,** with the other ways and their price.
2. It holds hashes of addresses. They can be found by trying addresses (S9 §9.4), so the list is personal data: Q-325, lawyer.
3. On one computer it is a second folder. That tests the procedure, not the protection.
4. **The list must live longer than the oldest backup,** otherwise a restore cannot erase again.

**If the list is lost for good, or does not reach the second place's number** and the rest cannot be found: the database stays closed until two things are there. (1) Every tenant is closed for sends for 30 days (§6.3). (2) A written decision of the owner, before anybody signs in, that deletions and opt-outs may be missing, and what is done about them.

**The new list then** (P-05): it goes on behind the **higher** of the two numbers, the last file we have and the one in the second place that a person has accepted. Otherwise the second place would call at every file. Its first file says "new beginning", with that decision, and names no file before it. **It begins with everything that the database still has** and that belongs into the list, each under its first entry number (my addition): otherwise the next restore, from an older backup, would not know it. Then a new backup.

The monitor reports `journal_late` from 60 seconds on, and `journal_stale` when effects wait for it.

### 5.3 Backups

| | S10a, local | S10b, staging |
|---|---|---|
| How | A copy of the running cluster (`pg_basebackup`) and every write-ahead file into an own volume of a throwaway stack | Automatic backup and recovery to a point in time of the managed database. It makes a **new** instance (search) |
| Who | The operator over the socket, as today. **No login for backups:** one that may copy the cluster can read every tenant past all row rules | The service. Who may restore is a right in the account |
| Where | Second volume on the same computer. **That is no backup against the loss of the computer** | Copy in the second account, with its own key |
| How long | Until the end of the test | 7 days (`DEPLOYMENT_PROFILES.md`), test value |
| Checked | Restored and compared in every run | Restored at least once a week by a job, plus the drills |

- The finding `backup_old` looks at the **newest time that can be restored**, not at the last successful job. Staging: warning from 30 minutes on, because the proposal for the loss is 24 hours there and 15 minutes later on.
- **What else belongs to a backup:** the digest of the images, the settings, the policy files, the numbers of the migrations. One file per release holds them (§7.5). **Never in it:** secrets.
- **Copies nobody thinks of.** `infra/local/.state/before-*.dump` on the owner's computer hold everything from before each upgrade, without an end date. The same is true of logs that a CI run stores. For real data both would bring erased people back. S10a gives such a copy an end date in its name (30 days, **a proposal;** for real data a lawyer's question), `make upgrade-status` names the expired ones, **and only the owner deletes them.**

### 5.4 Rights on a database without a superuser (Q-328). **To be tried first**

Our rules on rights rest on steps that only a superuser can do:

| Step | What it does | Without a superuser |
|---|---|---|
| `lock-rights` (SR-153) | Takes 16 built-in functions for advisory locks away from everybody and gives two of them back: the exclusive form to the owner and app, the shared one to app, from S07 on also approver and sender, from S08 on the inbound worker (lock list v0.4) | **It does not refuse, it only warns** (T, plain PostgreSQL): the answer is `REVOKE`, the exit code is 0, and the right stays open to everybody. Only the comparison afterwards notices it. RDS: not tried |
| Large objects | Takes the three functions away that write outside every table | The same |
| `CREATE ROLE`, attributes, limits | Our logins | **Not as written** (T): `s02-operator.sh` stops at `NOSUPERUSER`, which only a superuser may even say; `s03-` and `s04-` refuse, because PostgreSQL makes the creator a member of each new role. **So on such a service the main login can become any of our logins,** also approver and sender |
| Compare with the reviewed catalogue | Reads only | Possible |

**Why it matters:** the gates rest on it that only the logins of the lock list may take an advisory lock. Without it, any of our programs that was taken over could hold back all effects and suspensions of a tenant. And the separation of the logins (S07 to S09) then rests on one main login.

1. **S10a, local (U):** run every operator step as a login that may make roles and databases but is no superuser. **A warning counts as a failure, and after each step the comparison runs;** no step is believed because it ended without an error. The list of the steps that fail or warn is the result. This is a model of a managed database, **not a proof about RDS.**
2. **S10b, first hour of the account, before anything is built on it:** the same list on the real service.
3. If `lock-rights` or the separation of the logins fails there, the choices are: another managed service, a database that we run ourselves (more work, more risk), or accept it with a finding and an own limit on sessions. **The security reviewer decides, not the author** (Q-328).

**After every restore and every new version of PostgreSQL** the steps run again, in this order: roles, `lock-rights`, purge right (D-37), then the comparison. A physical copy brings the rights along; a dump brings no roles at all (search), but it does carry changed rights on built-in functions (T). One from before `lock-rights` does not have them. In both cases the comparison decides, not what we expect. PostgreSQL is raised together with this step: the comparison names a function that a new version brings (S4 §24.1).

## 6. The restore

### 6.1 The steps (Q-331)

T = the moment to which we go back. "Gap" = the time between T and the moment when the old database stopped. "Tail" = the time between the last file of the list and that moment. One command, `revenueos-restore`, leads through the steps, writes down each with its time, and goes on where it stopped.

| Step | What | Goes on only if |
|---|---|---|
| R0 | **Stop the old world.** All programs down; the logins of the old database closed; write down when. If it cannot be reached: withdraw the keys at the provider, so that nobody can send with them; then that moment counts as its end | The old database accepts no login of ours, or a person signs that it cannot be reached and the keys are withdrawn |
| R1 | Choose T. Check the list: every signature, no gap, **and it reaches the number in the second place.** Start the record of the restore: a file of its own beside the list, not in it | T lies within the backup; the list is whole. Otherwise §5.2, "lost for good" |
| R2 | Restore into a **new**, closed-off place: no way to a provider, to Temporal or to the internet | The database answers; the epoch does not fit or the last file is unknown |
| R3 | **Check:** checksums; number of the migration; markers with known hashes; rows per tenant against the last sign of life; FORCE RLS and the A-07 checks; tenant numbers | All equal. This is also the check "the right data for the right customer" (threat model B13) |
| R4 | **Rights and passwords:** steps of §5.4; missing migrations; **new passwords for every login and a new key for the journal program,** because an old backup brings back old ones, also one that was changed after a leak | Comparison without a difference |
| R5 | **Apply the whole outside list,** every entry by its ID, never by time (§6.2). A file that was `announced` at T and stands outside with the same hash becomes `written`; with another hash: stop, a person looks | Every entry has a result |
| R6 | **Show what would be erased again:** the orders of the list and what the daily clean-up would take; numbers per table and tenant. **Orders without a decision in the database stand apart.** A person agrees to exactly this list (its hash). Then erase, only what the erasure catalogue of S09 allows | Agreed, with name; 0 rows open. Searched with the marked names of the drill |
| R7 | **End what is good only once** (§6.3): sessions, sign-ins, step-ups, approvals, open actions. **Pause all open goals,** one row each in `restored_goals` | 0 open |
| R8 | **Compare with the providers** for the gap and the tail (§6.3): what was sent, booked, received; every open or counted meeting anew | Every send is assigned, or its tenant stays closed for sends |
| R9 | Empty Temporal, new namespace (§6.4) | 0 workflows |
| R10 | **Press the platform stop** if it is not pressed. Then in one transaction the new row in `database_epochs`, the first row in `journal_head`, and the last file of the list as known. Only now can programs start | The stop is read back |
| R11 | Start the programs, the journal program first. Signing in, reading, pausing, opting out work. **No model call, no tool, no send** | The monitor has made a full round without a new finding that nobody has looked at. **The owner has read what may be lost,** with the tail as "opt-outs between … and … may be lost", and has decided |
| R12 | **A person releases the platform stop** with the operator command of S07, with name and reason | R0 to R11 are closed. From B9 on: a second person agrees |

**R7 must come before R10.** A step-up confirmation whose use was lost would otherwise be good once more, if somebody were very quick.

**Between R10 and R12 there is no new kind of state:** it is the platform stop of S07, which already keeps model calls, tools and sends back, and already needs a person. S07 takes a platform without any row as stopped; a restored one *has* rows, perhaps with a release that is too old. So R10 always writes a new stop. While `restore_steps` has an open step, the database refuses to release **any** platform stop, and any tenant stop with the reason `restored` (S7 §14.1).

**The files go on behind the last *outside* number, in the new epoch** (J-08). Numbers in the database start again after a restore (T: stop 41 in the old one, the next stop was number 2). So nothing outside is named by such a number alone, always by epoch and entry.

**What the owner gets told,** always: from when to when data is lost, how long the tail is, how many requests got the answer "accepted" and are gone (from the access logs, if they survived), which tenants stay closed and why.

### 6.2 Taken away again, not given again (Q-332)

**The rule of R5: all entries that the list still has, by ID** (J-04). An entry has the time at which its transaction began, the recovery cuts by commit; "every entry after T" lost an opt-out that lay across T (T). For each entry: does `journal_entries` know epoch and number, or is the row itself there (random ID; for a running number, as at stops, number and time together, because numbers start again)? Then nothing, whatever became of it later. Otherwise the action of the table, and the new row is noted under this entry.

**Who does it** (J-10): the migration login, no program. The triggers let it write rows of the restore **only while `restore_steps` has an open step.** That holds for the rows below and for the reason `restored`; its other work, above all pressing the platform stop and the stop of a suspension (S07), needs no restore.

| In the gap | Table | What the trigger would normally ask | After the restore |
|---|---|---|---|
| Somebody opted out; end of a permission | `suppression_entries`, `contact_permission_ends` | Login approver, ingress or import | There again, before any program starts |
| Hold | `destination_holds` | The inbox item | Held again. **If the reply itself is gone, nobody can answer it:** the screen says "The reply was lost in the restore", and the only button is "Treat as opt-out" (J-06) |
| A stop was pressed | `stop_events`, `platform_stop_events` | Login approver or operator | Pressed again with the reason `restored`; for a tenant `source_ref` = epoch and number of the first entry |
| A stop was **released** | – | – | Not repeated. The old stop is still there; a person releases it anew |
| A tenant was suspended | `tenants` | Exclusive gate | Suspended again: only the `UPDATE`, under the gate; its stop is an entry of its own. The trigger's new row in `tenant_status_changes` is noted under the first entry. **The *lifting* is not repeated:** a tenant that was suspended and set free again in the gap is suspended after the restore, and a person lifts it anew. That is the safe side |
| A role or a person was ended | `user_role_ends`, `user_ends` | A supervisor's step-up (I1) | Ended again without one. **The end of the last supervisor is refused by I2;** then the entry goes to a person (§6.5) |
| A connection, webhook key or connector was closed | S08, S09 | Operator | Closed again |
| A role was **given** | – | – | Lost. A supervisor gives it anew |
| A person asked for deletion | `privacy_requests`, `erasure_orders` with the cause `restored` | A decision of the security role (I3) | The request is there again. If the order had run: erased again, in R6, after a person has agreed |
| A contact was erased, perhaps also imported, in the gap | `suppression_entries`, reason `erased` | – | The hash is known again, and the import refuses it |
| A period for keeping data was made shorter | – | – | Not repeated by itself; the security role sees it on its list and enters it anew |
| An audit export was made | `record_chain`, kind `lost` | The sealer | It holds rows that are gone now. The chain goes on **behind the last number of the outside list,** with an entry "restored, numbers … to … lost". So a number never stands for two different records, and the check of an old export stays true |

This table belongs to the owner's review of the rights (Q-332).

### 6.3 Nothing is sent twice (Q-333)

**The danger:** a mail that was approved at T and went out one minute later is, after the restore, approved and *not* sent. The database would allow it: its row in `action_dispatches` is gone. **And whatever stood still at T may have moved on in the gap** (J-07):

| State at T | What may have happened in the gap | After the restore |
|---|---|---|
| **Action `proposed`, `awaiting_approval` or `authorized`** | Approved and sent | `requires_human`, reason `restored`; never `blocked`, which would claim that nothing was sent. An approval that was given is void. The address counts as "perhaps written to" |
| Send begun or `unknown` | Settled | The normal way of S07: ask, never send again |
| **Action that had ended:** expired, `policy_changed`, `not_sent` … | Somebody pressed "again", and the new mail went out | Stays ended. **No "again" for any action that is older than the newest epoch of the kind `restored`.** A planned move (`moved`) loses no time and ends nothing |
| Created and sent after T | – | We know nothing about it. The start of the send stands in the list, if it is not in the tail; the provider's list has the rest. Each hit writes a row "perhaps written to" |
| Reply read, offer or invitation sent (S8) | Answered already | The reply may be fetched again, but `recovered_touches` refuses **every purpose, also the exceptions of S08** (S8 §3 K) |
| Meeting `requested` | Booked | `needs_person`; it keeps its slot. The calendar is asked with `list_booked` |
| Meeting `booked` or counted | Cancelled, moved, counted, reversed | **R8 reads every open or counted meeting anew.** A new check, or a reversal; the shown count is right only after that |
| Meeting made and booked after T | – | S08 would call it `not_ours`. R8 shows it to a person: the customer has it in the calendar |
| **Goal not ended** | Paused, cancelled, completed | **Comes back `paused`; a person resumes each one** (J-06). `restored_goals` says why. See below |
| Hold open | A person had answered it | Stays, is asked again. Safe |
| Limits per day and goal for sends | Used up | `recovered_touches` counts towards them |
| Permission given, contact imported | – | Lost. Safe side |

- **New table `recovered_touches`** (tenant, `covers` = `address` or `tenant`, hash of the address, **`goal_id`, may be empty,** kind, time, source `journal`, `provider`, `void_approval` or `tail`, epoch, `cause`, and `ended_at` with name and reason, written only by the migration login). S07's rule D1.9 (nobody is written to twice within 30 days) reads it too, for every purpose. The time is the latest possible one: for a void approval and for the tail the end of the old database.
- **It counts for the limits:** per tenant and day always, per goal where the goal is known. Code does this (S7 §6, rule 14), not D1.
- **The tail is always a hole** (J-05), also when the chain of files is whole. A list that just ends looks complete and never is. For sends and bookings it is closed only by the provider's *complete* list (`list_sent`, `list_booked`) from one hour before T until the end of the old database. If the provider cannot give it, nobody knows whom we wrote to: then the tenant gets a row with `covers = 'tenant'`, and every address of it is refused **for 30 days,** or until a person ends the row.
  - **It is a wait with a name of its own, `closed_for_sends`,** not S07's `contacted_recently` (P-11): that one ends the action, so people would write and approve for 30 days for nothing. An approval still expires as always. The screen says "Closed for sends until …" already at the draft and at the approval. Model calls and tools go on.
  - **Ending it early is an act of its own, possible also when the restore is long over** (P-04), for example when the provider's list comes on day 5. An operator command, with name and reason. The database permits it to the migration login without an open step, once, only from empty to set, and nothing else in the row changes.
  - **Only such a row can be ended:** `CHECK (ended_at IS NULL OR covers = 'tenant')`. A row for one address stands for a known or possible contact, and no list undoes that; it counts its 30 days, also after the tenant row was ended. Agreed with the author of S07.
  - **First the addresses, then the end** (my addition): the late list brings rows with the source `provider`. The migration login may add these at any time, because they only refuse. The command writes them and the end in one transaction.
  - One row for each `cause`: `sends_unknown`, `replies_unknown`, `list_lost`. Each ends for itself. A list of what was sent says nothing about opt-outs that came in.
- **Opt-outs in the tail:** those by mail are fetched (next line). Those pressed on our own screen are gone, and no provider can help. R11 says so, and a person decides (Q-342).
- **Replies that came in during the gap** are gone too, and the provider will not send them again because we had said "received". Among them may be opt-outs. So R8 also fetches the incoming messages of gap and tail; that is the function of Q-287 (S08). Without it: the same 30 days, cause `replies_unknown`.
- **Goals.** From `accepted`, `planning` and `running` to `paused`. `awaiting_approval` too, with `running` as the state to go back to, because what it waited for is void, and a resume into `awaiting_approval` is not allowed (D-28, D-55). `blocked`, `paused_budget` and `paused` stay as they are; nobody but a person gets them on. **Only their way back changes:** where it says `awaiting_approval` it becomes `running`; otherwise such a goal could only be cancelled (P-10). The deadline goes on running (D-56). *Price: a goal that had been completed in the gap must be looked at by a person, too.*
- **R7 writes no event `goal.paused`** (P-10). The contract knows only `operator_request`, `safety_stop` and `review_needed`, and the system may not write this event at all (S3, OD-5). Instead there is one row per goal in **`restored_goals`** (tenant, goal, epoch, state and way back before): insert only, only by the migration login. The screen reads it and shows "Paused by a restore". `row_version` goes up by one, so a command from before does not fit any more; the gap in the row of events is explained by this table.
- **Why `operation_key` alone is not enough.** It protects against the *same* action being sent twice, if the provider keeps to it. After a restore somebody would make a *new* action for the same person, with a new key.
- **Sessions:** a new secret file for the server ends them all (S9 §5.2), and the rows get an end. Attempts of a sign-in and step-ups die with them, because a step-up needs a session that has not ended (I1).
- **Repeat keys of requests** (7 days, D-01, D-23): keys from the gap are gone, together with their goals. A client that repeats its request makes the goal anew. It is safe only because `recovered_touches` knows the people of the lost goal. Keys that had been deleted are back; the daily clean-up takes them.
- **Money.** Model calls of the gap were paid, but their cost is gone from our books. Today only the mock exists. For a real provider: the tenant's day and the month stay closed for calls until a person has entered the amount from the provider's bill. **No path exists for that entry. So no real model provider before it does** (S04-SEC-20); it belongs to the stage that brings the first one.

### 6.4 The outbox, the inbox and Temporal (Q-334)

- **Outbox and inbox come from the same moment T.** An event that was delivered after T is waiting again; its effect in the database is gone as well, and so is its receipt. It is delivered again and has its effect once. Nothing to repair.
- **Temporal is not from the moment T.** Its workflows know steps that the database does not, and goals that do not exist any more. **Repairing them one by one would be guessing.** So all are ended, and the monitor starts one for each open goal from PostgreSQL; it finds the goal paused and waits. `WORKFLOW_VERSIONING.md` §6 has this way ("last resort", tried with the present code, C), and S07 has the case "Temporal loses everything while an action is unknown" (K7-14). A new namespace instead of ending them one by one: then no late answer of an old worker can arrive.
- **For this to be true, nothing may stand only in Temporal.** A test ends all workflows at random moments and compares the results with a run without it. Every wait must be calculated from a time in the database. S03 to S08 say so; the test looks for the first exception.
- So **if only Temporal is lost,** only R9 is needed, without a platform stop and without pausing goals.

### 6.5 What this costs

- Approvals and roles of the gap must be given again, and every open goal must be resumed. People who were waiting for a message do not get it for 30 days, and a whole customer can be closed for sends that long. The owner decides whether they accept this (Q-333).
- If the only supervisor got the role in the gap, the tenant has none: that is the operator command of S09 (Q-317).
- **An old database can come back.** R0 closes its logins; if it could not be reached, it is destroyed as soon as it answers. Until then both worlds exist, and only the withdrawn keys keep the old one from sending.

## 7. Going back to the older release (Q-336)

### 7.1 Why it does not work today

Two locks, each right for itself (C): the API accepts exactly the schema numbers in its own list, and relay, workers and monitor compare every right with their own catalogue. Release N knows nothing of the migration of N+1. **So if N+1 has a migration, "roll back the image" ends in something worse than a standstill: half of N runs** (T). The API is not ready, relay and activity worker refuse, but monitor and agent worker start, because their own rights did not change and they do not look at the schema number. The old code cannot take the migration back either. D-51 accepted this only "while everything runs locally". Taking the migration back is refused as soon as there are new data.

### 7.2 The rule

1. **Widen first, narrow later.** A release may add. What the release before it needs is taken away one release later at the earliest (R §4.5).
2. **The migration says so itself.** **The list of what is new stands in the release file of N+1** (§7.5), made from the constants of §7.3: "0013 fits to every program from 0012 on; new are these tables, columns and rights". The row in the table `schema_compat (revision, fits_since, list_sha256)` only points to it. *Not chosen, as v0.1 had it: the list itself in the database.* The login that could give a wrong right could also write that row, and the check exists to notice exactly that (J-13).
3. **Release N accepts a newer schema only** if a line leads from there back to a number N knows, everything N needs is there exactly, and what is *more* than in its own catalogue is exactly the declared list. An undeclared right too many still stops it. The command `rollback` hands N the file; its hash must be the one in `schema_compat` **and** the one in the signed record of the release. **Every program looks at the schema number, also monitor and agent worker.** So the check stays as strict as it is, it only learns to read one page more.
4. **A test proves the claim,** not the author: the whole suite of release N runs against the schema of N+1, with rows in it (S02-SEC-60).
5. **Read first, write later.** Release N must know a new kind of event before anybody writes it; otherwise the old relay puts it aside for good (S8 §5.3). So N+1 may *read* the new kind, and it *writes* it only after a switch that is set when going back is no longer planned. The switch is a setting of the release, not a row that a program can change.
6. **Workflows:** a change stands behind `workflow.patched`. If old code must meet newer histories: end all and start again from PostgreSQL (§6.4).
7. **One release at a time, and the way back ends** when the switch of rule 5 is set or a narrowing migration has run. From then on the way back is a restore, with everything in §6. The deployment command says this before it goes on.

The first release that has this rule cannot be taken back below itself.

### 7.3 A first step already in S05 (proposal)

The rule counts only for migrations that say what they are. A migration is frozen once it is merged, so each stage that says nothing is a gap that cannot be filled later. **The smallest step, for 0006 on:** three constants in the migration file.

```python
FITS_SINCE = "0006"   # oldest release whose whole suite was run against this schema; its own number = nobody has tried
NARROWS = ()          # what an older release needs and this migration takes away or makes stricter
FITS_TEST = None      # name of the test run that proves an older FITS_SINCE; None: only the own number is allowed
```

- `check_migrations.py` refuses a migration from 0006 on without them. It does not judge whether they are true, but it compares the number, see below. **No program reads them,** no table, no change of a check at the start, nothing for the owner to do.
- **The safe value is the migration's own number.** `"0006"` is right in 0006 and wrong if somebody copies it into 0007: there it would claim that 0006 fits. So the check demands the own number, **unless a third constant names the test run that proves the older one** (J-13). So S05 has no extra test.
- One sentence for authors: a new kind of event gets its reader in one release and its writer in the same or a later one, and `NARROWS` names it as "new event" if it is the same.

S10 later fills `schema_compat` from these constants and adds the test. **It is not decided;** the author of S05 (work package B3) would write it. 0001 to 0005 stay as they are.

### 7.4 The drill

Under a steady load of invented goals, with a pause, an opt-out and a send in it: N runs → migration (adds a table, a column, a right and an event) → N+1 → new goals → back to N → N+1 again. Expected: no goal lost, no event put aside, no second send, no answer other than 503 with `Retry-After` in the change. Time measured per step. The migration and the event of the drill live in `tests/` and are **never** in the shipped chain.

### 7.5 One file per release

Digests of the images; the commit; the number of the schema and how far back it fits; the hash of the settings without secrets; the policy files; the list of parts; the results of the scans; the list of what is new in the schema (§7.2); the public key of the journal program (§5.2); who approved. `deploy`, `rollback` and `restore` take **only** such a file, never a loose version name.

## 8. Images, parts, Terraform

### 8.1 Images

- One build file; one image per program from the same base, so that no program carries the entry of another. Base image by digest, packages from `uv.lock`, no build tools in the result, own user without rights, file system read-only, no shell if a program does without.
- The image knows no secret, no `.env`, no test key, no fake provider, no migration of a drill. A scan of the finished image proves it.
- **Same source, same digest?** A second build on another machine is compared. If it differs, the record says where; it is no gate.

### 8.2 List of parts, scans, signature

- One list per image with system packages, Python, browser packages **and the Rust packages inside `temporalio`** from the lock file of its source package (S03-SEC-66). A test takes one known package of each kind and expects it in the list.
- Scan against known faults: a serious fault stops the release; an exception needs a name, a reason and an end date, and only the security reviewer enters it.
- **Signature: part (b).** It needs a registry and an identity of the build (B8). Locally only the digests are compared. The pinned versions of the CI actions were never checked against their source (R); that is done before CI may deploy anything.

### 8.3 Terraform (Q-339)

What can be proven without an account: form, types, our own rules on a plan with **invented answers** instead of the cloud (search: Terraform and OpenTofu both have such stand-ins). The tool and its AWS part must be downloaded; both are pinned by hash.

**What this does not prove:** that the cloud accepts it, that names, limits and versions exist, that a right really works, that a network is really closed, what it costs. So the result is called "checked without an account", never "works".

Our rules, each with a planted offence: database not public, encrypted, protected against deletion; storage private, versioned, encrypted; no network open to all but the entrance; no right with `*`; no secret in a variable, an output or the state file; logs with an end date; everything with the label `synthetic-only`; no peering to another account; the deploy identity only from the protected branch and the environment `staging`, never from a foreign copy of the repository; backups in the second account, which the first cannot delete.

`apply` exists only in CI, and only after a person has seen the plan. **S10a has no command that could reach an account:** a check refuses `apply`, `import` and AWS settings in the scripts.

## 9. Temporal: managed or own (OPEN-04, Q-322)

| | Managed service | Own server |
|---|---|---|
| Work | Contract, access, network | Server, its database, upgrades, certificates, own backups, own alarms, at night too |
| Sign-in | Own keys or certificates per program | **Off by default:** without a setting every request is allowed (search; the page is old). Must be switched on and tested |
| Loss of a machine | The service's task | One server with one PostgreSQL has no second one (search) |
| Region | Mumbai and Hyderabad exist (search) | Where our database is |
| Data | IDs, codes, times, states. No text (C, S9 §9.4). **A processor more** in the contract | Stays with us |
| Limiting the monitor to "may only start `GoalWorkflow`" (S03-SEC-62) | Rights are probably only per namespace (unchecked) | Own rule can be written |
| Money | §3.1 | Database and containers; unknown. And the time of a person |

**Recommendation: the managed service for staging,** for three reasons. We have nobody who can run a second database cluster at night. §6.4 makes us independent of its backups. And the histories hold no text. **Conditions:** the region of Q-321; a contract; one credential per program; a namespace of its own per environment; the wide right of the monitor written down as a risk, if it cannot be made narrower. The owner decides together with the security reviewer; a new dated section in ADR-003.

**S10a (a):** the programs learn TLS and a credential per program; tested against a local server that demands both. A plain local server refuses nothing, so this row needs one with sign-in switched on. We also **count the actions per goal**, which gives the price later. How old `patched` branches and histories go is **not decided here: Q-343,** because it ends a ruling (OD-12, "in S03 no patch branch and no history file is ever removed"). My proposal: when no open workflow is older and no release that needs them can come back, by the three steps of `WORKFLOW_VERSIONING.md` §4. Until then nothing is removed.

## 10. SLO, load and chaos

### 10.1 What may be said after which measurement

| Row of B §13.3 | On our computers | In staging | Only with real use |
|---|---|---|---|
| Goal accepted, 95 of 100 within 800 ms | A number with date and machine: "local measurement". Good for comparing two of our releases | **Baseline** | – |
| First sign of life in the chat within 2 s | The same | Baseline | – |
| Accepted goal is never lost; no action without right; suppression; tenants apart; workflows go on | **Can be tested here,** on plain PostgreSQL, with invented data: they are about logic, not speed | Again, on the real services | – |
| 99.9 % a month | No | Only that the measuring works | Yes, S11 |
| Loss at most 15 min, back within 4 h (staging: 24 h, 8 h) | How long *our* steps take, with a small invented database | **Measured in the drill** | – |

**"SLO baseline measured" is met only by the third column.** A local number never enters the gate record under this name.

### 10.2 Load (Q-326)

- **There is no load model.** The blueprint asks for one before any promise. My stand-in, so that a script can be written, **invented and marked as such in every report:** 5 tenants, 40 people, 60 goals an hour, 10 times that for 5 minutes, one tenant with half of everything.
- Requests come at fixed times, whether the answer to the last one is there or not. Otherwise a slow server slows down its own test and looks good.
- Reported: 50, 95 and 99 of 100, errors by kind, connections, waiting for locks, age of the oldest event, cost per goal in database size and Temporal actions.
- **Until something breaks:** the load rises until the first limit. The report names the limit, not only the good numbers. Known narrow places: one row of the month for all tenants, good for 50 at once (S04 gate), one gate for the platform (S07).
- On this shared computer only a short run with little load (order: nothing heavy). A longer one needs a time agreed with the coordinator, or the hosted runner.

### 10.3 Chaos: the list of B §17.3

| Fault | (a) local | (b) staging |
|---|---|---|
| API or worker killed | Yes. Exists for S01 to S04 (C); here with two copies and under load | Container stopped by the platform; does the entrance take it out of use in time? |
| Network cut | Between our containers, both ways, also for 10 minutes | Between zones |
| Database fails over | Stop and start; connections cut. **No real failover** | Forced failover |
| Object storage gone | Outside list cannot be written. After 60 seconds sends and model calls wait, opt-outs and stops go on (§5.1) | The real service |
| Secret changed | Yes (§11.4), under load | With the secret service |
| Recovery to a point in time | On a plain PostgreSQL (§6) | **On the managed one** |
| Old workflow histories | Yes | Yes |
| Release taken back | Processes and images (§7) | Deployment service, step by step |
| Wrong DNS or certificate | Certificate expired or for another name, for all our outgoing connections | Real names |
| Emergency rule of the web firewall | No | Yes |

Every case has a condition that must hold **during** the fault, not only after it: no accepted goal lost, no second send, no foreign tenant, stopping and opting out possible or clearly refused.

## 11. Programs, entrance, secrets

### 11.1 The profile `staging`

Today every program refuses it. That stays so in S10a. The code behind it can be written and tested, but **the word `staging` is accepted only by a build of S10b**, after B1. It then demands: a real identity provider and no synthetic key; TLS to database and Temporal; an epoch that fits and a fresh mark; no fault switch; no fake provider except those named for staging; `data_kind = 'synthetic'` (S9).

`revenueos-web` keeps its rule: it listens only to its own computer and has **no setting for another host.** The entry server runs as a second container in the same task and speaks to it over the internal address (unchecked for the service). Its public name is the only thing that must be told to it for the check of `Origin`: a seam with S06 and S09, and it must be a fixed value of the release. Nothing that was made for a single trial on a telephone becomes such a setting.

### 11.2 One program, one login (Q-337)

| Today | S10a |
|---|---|
| Relay with relay and app login | Two processes: the relay reads events and marks them; the dispatcher delivers and holds the app login. A test proves that the relay's process has no other string in its environment (S02-SEC-58) |
| Activity worker with the app login | Own role `revenueos_worker` with only what the activities need (S03-SEC-58, Q-178). The API's role loses what only workers used |

Both change rights, so both need the owner's review before the merge. **After the split a take-over of the relay no longer reads all tenants;** one of the dispatcher still does, tenant by tenant.

### 11.3 Entrance and limiter (Q-338)

- **Entry server** (one image, fixed settings): TLS, time limits, body at most 64 KiB counted while it streams, answer 413 in our form `ErrorV1`, webhooks on a way of their own with their 1 MiB. The three upload tests of S01-SEC-80, which run against `revenueos-web` from S06 on (Q-224), run against this entrance too.
- **Limiter, two places.** At the entrance per address: rough, against floods. In the API per person and tenant: exact. **Never limited:** pressing a stop, pause, cancel, opting out, webhooks that are correctly signed, signing out.
- **Before the audited refusals** (SR-75, Q-165): of refusals of one person and kind, the first 20 in a minute are recorded one by one, the rest as one row with a number. Answers 429 are only counted. So nobody can fill the audit table, and nothing disappears silently.

### 11.4 Secrets and emergency access (Q-340)

| Secret | Changing it | What stops meanwhile |
|---|---|---|
| Passwords of the logins | New one stored, program reads it again when a sign-in to the database fails; open connections go on | Nothing longer than one new try |
| Server secret of `revenueos-web` | New file | All sessions end. On purpose |
| Client secret at the identity provider | Two valid for a time, if the provider can do it (unchecked) | Signing in |
| Webhook keys | Two at a time (S8) | Nothing |
| Temporal credential | Two at a time, or restart | Workers for seconds |
| Key for the hash in logs (SR-14) | New one | Older log lines can no longer be joined |
| Key that signs exports | New one; the old public one stays for checking | Nothing |
| Key of the journal program (§5.2) | New one in a new epoch or after a leak; the old public one stays as long as its files | Sends, for as long as no file can be written |
| Keys of the cloud | None stored: short-lived identities | – |

**Two causes, two commands:** by calendar, with overlap; after a leak, at once and without overlap, then look at what the old one did. After every change each program must pass its start check again. **And after a restore everything is changed (R4).**

**Emergency access to the database** (RR-14, A-13, RR-11): nobody has a standing login. A person asks, a second one agrees, a login exists for one hour, reads only, everything is recorded outside the database. Writing needs a second request. **Without the second person of B9 this is only a rule on paper.** Locally the owner has the superuser anyway; S10a tests the procedure with an invented second person and says so.

## 12. Seeing what happens

### 12.1 What leaves a machine

Before anything leaves, the 11 gaps of ADR-010 are closed, one test each: fixed texts instead of free ones, foreign loggers filtered, *values* checked and not only names, unknown fields thrown away, a client's trace header ignored, FastAPI's own telemetry switched off, the unsalted hash replaced (SR-14, Q-132), `principal_sub` replaced (Q-131).

- S10a: one collector on this computer that writes to a file. A check refuses any other target (R, L1).
- Marks are planted in every input (goal text, address, reply, key, token) and must be nowhere in logs, traces, metrics, crash reports.
- **No tenant and no person as a label of a metric.** Traces carry the tenant as a field, never a text.
- The collector may be dead, slow or full: requests go on, and what was dropped is counted. **No alarm on law or safety rests on a sampled signal.**

### 12.2 Alarms

Each alarm has a planted cause in a test, a runbook and an owner. "Call" = wake somebody, "list" = next working day.

| Alarm | When | |
|---|---|---|
| Something was sent twice, without a right or after an opt-out (S7) | Once | Call |
| Record chain broken; `gone_back_at` set; epoch does not fit; list shorter than the number in the second place; **there the same number with another hash, or a lower one** | Once | Call |
| Rights differ from the catalogue | Once | Call |
| `journal_late`, `journal_stale` (effects wait); restorable time old | 60 s; 30 min in staging | Call; list |
| Oldest event or workflow task waits | 5 min | Call |
| Action needs a person; three unknown in a tenant | Once | List; call |
| Stop pressed and not settled | 30 s | Call |
| A gate held (`who_holds`, S4, S7) | 10 s | List; 5 min: call |
| Errors or slowness beyond the target | Two windows, short and long | Call or list |
| Request of a person near its date; erasing stands still | By S09 | List |
| Money: half, all of the monthly limit | Once each | List; call |
| Sign-in fails for everybody; certificate ends in 14 days | – | Call; list |
| No sign of life of the monitor | 5 min | Call (§12.3) |

Values are proposals (U). Findings of the monitor keep their names.

### 12.3 Who watches the monitor (Q-329)

- After each **complete** round the monitor sends a sign of life outwards: a number, the time, "looked at everything" yes or no. A round that could not check something is no sign of life.
- The receiver stands **outside** what it watches. If nothing comes for 5 minutes, *it* calls the person. So it also notices when the whole computer or account is gone.
- **It is also the second place of §5.2:** it keeps number, hash and time of the files of the last 30 days, calls if none comes for 5 minutes, and at once if a number comes back with another hash or a lower one comes.
- Once a month a test alarm goes to the real phone, and a person must confirm it. An alarm nobody has ever heard is none.
- S10a: the receiver is a second small program in another container. **That proves the logic, not that somebody is woken.** For staging: a service outside the account, or at least in the second account, and B10.

The monitor's login stays as narrow as it is: IDs, states, times. It gets the ages of journal, epoch and gates, and no content. Whether a watchdog may *end* a session that holds a gate too long is another question: Q-316, S07.

## 13. Runbooks and drills

New: `DEPLOY.md`, `BACKUP_RESTORE.md`, `SECRET_COMPROMISE.md`, `STUCK_QUEUE.md`, `PROVIDER_OUTAGE.md`, `MONITOR_SILENT.md`. The others of B §21 come with their stages.

**"No runbook is considered valid until someone other than the author executes or tabletop-tests it"** (B §21). In S10a another agent runs them from the text alone, without questions to the author, and notes every place where it had to guess. That finds bad texts. **It does not replace a person** (B9), and the gate record says so.

## 14. Crash points

Each: kill at the point, start again, same command. The result must be the same as without the kill.

| No. | Killed | Expected |
|---|---|---|
| K10-1 | Journal: file announced, not written; written, not noted | Written now with the same bytes, also if the source row or the key has changed since; noted. One file, one number, the database "fits" in both cases |
| K10-2 | Journal: half a file | It has no final name, so nobody reads it; written anew; the chain of files stays whole |
| K10-3 | Restore after R2, before R4 | Closed. Old passwords open nothing, because no program passes the epoch check |
| K10-4 | In the middle of R5 or R6 | Goes on; every entry has one result |
| K10-5 | R7, half the approvals void or half the goals paused | The rest follows; none is used |
| K10-6 | Between the platform stop and the epoch row (R10) | Closed. Epoch, first `journal_head` and last file are one transaction |
| K10-7 | Answer to the commit of the epoch row lost | "Unclear, please look". What is stored counts, and the stop is there in both cases |
| K10-8 | Migration of N+1 killed; container killed in the change between N and N+1 | Schema old or new, never between; the other copies go on |
| K10-9 | Password changed in the database, not yet stored, and the other way round | One of the two works; the command goes on or back; no program is shut out for good |
| K10-10 | A **second** disaster during the restore | Begin again at R1; the outside list still has everything |
| K10-11 | Collector, receiver or limiter dies | Work goes on; for the receiver: a call |
| K10-12 | Power cut right after `written` | The file is there. Only a real power cut proves it; here a test looks that `fsync` on file and folder comes before `written` |

## 15. Negative cases (before code)

"Exit" = belongs to the exit row of the blueprint. "Where": L = logic that can be fully tested on our computers, S = only in staging, L+S = both, and both are needed. **No "yes" counts for the exit by a local run alone:** the exit row stays BLOCKED until the timed drills have run in staging. The test names are rows of §16.

**Restore**

| No. | Case | Expected | Test | Planted fault that must turn it red | Exit | Where |
|---|---|---|---|---|---|---|
| N10-01 | A program starts on a restored database: recovery to T; dump into a new cluster; dump with `--create`; restored behind a running program; **a connection opened while the recovery still runs** | Refusal `database_not_released`; API 503; the monitor starts no workflow; nothing written over that connection after the recovery | SEC-01 | One of the three facts is left out; the timeline is read from the control file | yes | L+S |
| N10-02 | **The two ways that change none of the three facts:** base backup or old disk without the signal file, also after a lot of work in it; dump loaded over the existing database | Last file unknown: `gone_back_at` set in the first round of the journal, call | SEC-01 | Number compared without the hash; the write position is asked instead | yes | L+S |
| N10-03 | A program writes an epoch row, or a person skips a step of the restore | No right; the command refuses the later step | SEC-01 | The app role gets INSERT | no | L |
| N10-04 | Restore for the wrong time, from another environment, a backup with one file missing or changed | R3 refuses and names it | SEC-02 | The check looks only at the exit code of the restore | yes | L+S |
| N10-05 | The operator steps are left out after a restore; one right too many; `lock-rights` missing | R4 refuses; no program starts | SEC-03 | The comparison runs before the steps, not after | yes | L+S |
| N10-06 | A password that was changed after a leak, tried after a restore to a time before it | Opens nothing | SEC-03 | R4 keeps the old passwords | no | L+S |
| N10-07 | **A person was erased in the gap** | Marked name and address nowhere in the database, before a program starts | SEC-04 | One order is taken out of the list | yes | L+S |
| N10-08 | Somebody opted out, asked for deletion or was put on hold in the gap | Suppressed, asked, held again | SEC-04 | Entry applied only after the start of the programs | yes | L+S |
| N10-09 | Stop, suspension, end of a role or person, withdrawn key in the gap | All in force again | SEC-04 | One kind of entry is left out | yes | L |
| N10-10 | Release, role given, approval, permission in the gap | **Not** repeated; not in the outside list at all | SEC-04 | The list also writes releases | no | L |
| N10-11 | Outside list: hole, wrong hash, wrong order, foreign environment, missing; **last three files cut off; one opt-out left out and all hashes computed again; an invented erasure order; signed with an old key** | Restore stays closed and says which files | SEC-05 | The signature is not checked; the second place is not asked | yes | L+S |
| N10-12 | Outside storage away for 10 minutes | Opt-out, stop, pause, reject still get their answer; `journal_late` after 60 s, **and from then on no send, booking, tool or model call;** the result of a call that had started is stored; afterwards everything is there and goes on | SEC-05 | `written` is set before the file is there; the mark is also asked in T2 | no | L+S |
| N10-13 | **Approved at T, sent one minute later, restored, programs start** | 0 second sends in the provider's book. **The same with an old disk copy that nobody announced** | SEC-06 | Approvals stay valid; D1 does not ask for the mark | yes | L+S |
| N10-14 | Action made and sent in the gap; the same person gets a new proposal, **or an offer, an invitation or a cancellation under the exception of S08** | Refused for 30 days, also by direct SQL as the sender | SEC-06 | D1.9 does not read `recovered_touches` | yes | L |
| N10-15 | Hole in the list, **or only the tail,** and the provider has no list or says "cannot" | Tenant closed for sends; opens only after 30 days or by a written decision | SEC-06 | A list that ends is taken as complete | yes | L |
| N10-16 | Opt-out by reply in the gap, which the provider does not send again | Found by fetching; without fetching the tenant stays closed | SEC-06 | R8 asks only for sent, not for received | yes | L; real provider S |
| N10-17 | Session, sign-in, step-up, repeat key from before the restore is used | 401; refused; refused; as §6.3 | SEC-07 | The old secret file stays | no | L |
| N10-18 | Platform stop pressed in the gap; released in the gap; never pressed | Pressed in all three cases when the first program starts | SEC-08 | R10 trusts the restored rows | yes | L+S |
| N10-19 | The platform stop is released before R8 is complete, by one person where two are needed | Refused | SEC-08 | The command does not look at the open steps | no | L |
| N10-20 | Temporal is ahead of the database; behind it; empty; an old worker answers late | Every open goal goes on once, none twice, no orphan | SEC-09 | A wait stands only in Temporal | yes | L+S |
| N10-21 | The old database comes back while the restored one works | No program connects to it; the provider refuses its keys | SEC-10 | R0 only stops programs and closes no login | yes | L+S |
| N10-22 | Record chain after a restore; old export checked | Goes on behind the last outside number; old export stays valid | SEC-04 | The chain goes on from T, so a number exists twice | no | L |
| N10-23 | Kill at K10-1 to K10-7, K10-10 | As in §14 | SEC-11 | A step notes "done" before it is done | yes | L |
| N10-24 | Drill with a time measurement: loss and duration | Both are in the record, with the size of the database | SEC-12 | The clock starts only when the restore command does, not at the outage | yes | **S** (locally only our own steps) |
| N10-71 | Opt-out begun before T and committed after it; entry whose row is already there; entry of a stop that was released later | There again; nothing; nothing | SEC-04 | "Every entry after T" | yes | L |
| N10-72 | Two restores one after the other, the second to a time before the first; numbers of stops start again | Each fact once; no entry stands for two stops; the files go on behind the last outside number | SEC-04 | Entries compared by running number only | yes | L |
| N10-73 | R6 without agreement; agreement to another list; order for a table or row that the catalogue does not allow; order without a decision in the database | Nothing erased; refused; refused; shown apart, erased only after agreement | SEC-04 | The list is applied like an opt-out | yes | L |
| N10-74 | The migration login writes a restore row while no step is open; it presses a platform stop then; it releases one while a step is open | Refused; allowed; refused | SEC-08 | The trigger looks only at the login | no | L |
| N10-75 | States of §6.3, one of each, moved on in the gap: "again" on an ended action; after a planned move; meeting asked for, booked, counted, made after T; hold without its reply | As in the table; "again" refused; "again" allowed after a move | SEC-06 | "Again" looks only at `restored` actions | yes | L |
| N10-76 | Goal paused, cancelled or completed in the gap; goal in each open state at T, **also paused or blocked before T out of `awaiting_approval`** | All open ones paused or as they were; each can be resumed by a person; one row for each that R7 changed in `restored_goals`, no event `goal.paused`; none works before | SEC-08 | Goals are left as at T | yes | L |
| N10-77 | The mark is 61 s old, in the future, missing, `gone_back_at` set; written by app, agent or sender; app tries to take `gone_back_at` back | Wait `journal_stale`, action stays `authorized`, an opted-out one still ends; refused: no right | SEC-05 | "Older than 60 s" with the clock of the program | no | L |
| N10-78 | List lost for good; database released without the two conditions of §5.2 | Refused | SEC-05 | The restore treats "no list" as "nothing to do" | yes | L+S |
| N10-79 | A table without "in the list" or "not, because …" | Build red | SEC-04 | – (planted table) | no | L |
| N10-80 | **Two journal programs at once,** 100 rounds; one of them loses its lock in the middle of the round | 0 times "gone back", no number twice; the one without the lock writes no mark | SEC-05 | No lock; mark written on the other connection; one look instead of two | yes | L |
| N10-81 | Killed after the announcement; then the source row is changed, erased, the key changed | File n is written with the hash that was announced | SEC-05 | The file is made again from the rows | yes | L |
| N10-82 | **Row for a whole tenant ended** after R12, with a late list; ended twice; without a name; by app or sender; **`ended_at` on a row for one address, also by the migration login** | Ended, and the addresses of the list still refuse; all others refused, the last by the CHECK | SEC-06 | CHECK taken away; end without the addresses | no | L |
| N10-83 | Second place: same number with another hash; lower number; huge number; new list after "lost for good" | Call; call; a person chooses the note that counts; it goes on behind the higher number, and a restore from an older backup finds every opt-out | SEC-05 | It keeps only the highest number; the new list begins empty | yes | L |
| N10-84 | Tenant suspended before 0012; `UPDATE` of another column of `tenants`; suspended and set free in the gap; suspended by a restore | An entry; no row; suspended; no second entry | SEC-04 | 0012 writes no first rows; trigger at every `UPDATE` | yes | L |
| N10-85 | **Every value of `NotAllowedReason`, also one that nobody knows, × every caller:** tool asked for, tool run, plan, model call, step, deadline, end of a budget pause. Tenant suspended **and** stopped | No tool, no call, no error; only the last two pass over `held`, `stop_engaged`, `journal_stale`; for the suspended one nothing | SEC-05 | A value the gateway does not know counts as allowed; the stop is named before the suspension | no | L |
| N10-86 | The mark is missing for 2 minutes between the model's answer and the tool | No refusal recorded, no second paid call; the tool runs within about a minute after the mark is back | SEC-05 | The refusal is recorded; the goal sleeps an hour | no | L |

**Going back, images, Terraform**

| No. | Case | Expected | Test | Planted fault | Exit | Where |
|---|---|---|---|---|---|---|
| N10-30 | Release N on the schema of N+1, declared as widening | Starts, whole suite of N passes | SEC-13 | The declaration is missing | yes | L+S |
| N10-31 | `FITS_SINCE` older than the own number without a named test run; migration declared as widening that narrows: column gone, stricter CHECK, right taken away | Red before the merge | SEC-13 | Only the text of the migration is searched | yes | L |
| N10-32 | Undeclared right too many on the newer schema; **the row in `schema_compat` changed so that it fits; monitor and agent worker of N on an undeclared schema** | N refuses to start, every program | SEC-13 | "Newer schema" switches the comparison off | no | L |
| N10-33 | N+1 has written a new kind of event, then N comes back | Cannot happen before the switch; after it the command refuses to go back | SEC-14 | N+1 writes at once | yes | L+S |
| N10-34 | Old worker meets a history of the newer code | The replay test stops the release; the drill ends all and starts again, no step twice | SEC-14 | A change without `patched` | yes | L+S |
| N10-35 | Drill of §7.4 under load | No goal lost, no event put aside, no second send; time measured | SEC-15 | One copy of N+1 stays and goes on writing | yes | L+S |
| N10-36 | Kill at K10-8 | As in §14 | SEC-15 | Migration without one transaction and without a time limit | yes | L+S |
| N10-37 | Image with a secret, `.env`, test key, fake provider, shell tools, user `root`, base without digest | Build red | SEC-16 | One of each is planted | no | L |
| N10-38 | A known package of each kind is missing in the list of parts; a serious fault without an exception; an exception past its date | Release red | SEC-16 | The Rust part is left out | no | L |
| N10-39 | Terraform with each offence of §8.3 | Red, with the name of the rule | SEC-17 | Rule list empty: 0 rules checked must be red too | no | L |
| N10-40 | A copy of the repository from outside, another branch, a job without approval tries to deploy | No identity | SEC-18 | Trust without the condition on the branch | no | **S** |
| N10-41 | `apply`, a cloud key or an address of a cloud in S10a | Check red | SEC-17 | – (planted line) | no | L |
| N10-42 | Unsigned image, wrong digest, image without a release file | Deployment refuses | SEC-18 | Name instead of digest | no | digest L, signature **S** |

**Programs, entrance, secrets**

| No. | Case | Expected | Test | Planted fault | Exit | Where |
|---|---|---|---|---|---|---|
| N10-50 | The relay looks for an app login in its environment, files and memory of settings | None | SEC-19 | The start script hands on all strings | no | L |
| N10-51 | The role of the activity worker on every table it does not need | Refused | SEC-19 | It inherits from the app role | no | L |
| N10-52 | Profile `staging` in S10a; in S10b with synthetic key, without TLS, with a fault switch, with a fake | Refused each | SEC-20 | Check only for `production` | no | L |
| N10-53 | Upload of 64 KiB + 1, chunked, with a wrong length; slow headers | 413 in our form; cut off | SEC-21 | The entrance trusts `Content-Length` | no | L+S |
| N10-54 | 1,000 refusals a minute by one person; at the same time a stop and an opt-out | 20 rows and one with the number; stop and opt-out get through | SEC-21 | The limit counts before it looks at the route | no | L |
| N10-55 | Each secret changed under load, by calendar and after a leak; one program does not notice | §11.4; the program refuses and is reported, the others go on | SEC-22 | Old and new stay valid for ever | no (H6: yes) | L+S |
| N10-56 | Temporal without a certificate, with that of another program, of another namespace | Refused | SEC-23 | The server without sign-in | no | L+S |
| N10-57 | The monitor's credential ends a workflow or starts another one | Refused, **or written down as an accepted risk** | SEC-23 | – | no | S (depends on Q-322) |
| N10-58 | Emergency login: without a second person, after an hour, writes | Refused each | SEC-24 | The end is only a note | no | L; real people S |
| N10-59 | Operator steps as a login without superuser | List of steps that fail **or only warn,** compared with the expected one; `lock-rights` stands in it | SEC-03 | Only the exit code is looked at | no | L model, **S** real |

**Seeing, load, chaos**

| No. | Case | Expected | Test | Planted fault | Exit | Where |
|---|---|---|---|---|---|---|
| N10-60 | Marked texts, addresses, keys in every input, also in crashes and foreign loggers | Nowhere in logs, traces, metrics | SEC-25 | One free text in a message | no | L+S |
| N10-61 | A tenant or person as a label; a collector with an outside target | Check red | SEC-25 | One of each is planted | no | L |
| N10-62 | Collector dead, slow, full | Requests as before; losses counted | SEC-25 | Sending inside the request | no | L+S |
| N10-63 | The cause of each alarm of §12.2 | Exactly this alarm, in time; none without a cause for an hour | SEC-26 | One threshold ten times too high | no | logic L, a person **S** |
| N10-64 | Monitor dead; hangs; sees nothing; runs but could not check; whole computer gone | Call after 5 minutes in every case | SEC-27 | A sign of life at the start of the round | no | L; phone **S** |
| N10-65 | Backup job green, but the newest restorable time is old; backup that cannot be read | `backup_old`; the weekly restore is red | SEC-26 | The alarm looks at the job | yes | L+S |
| N10-66 | Load report without date, machine, model, size of the database; a slow server that would hide its waiting time | Not accepted; requests at fixed times show it | SEC-28 | The next request waits for the last | yes | L+S |
| N10-67 | **A local number is named "baseline", "SLO" or "staging" in a record** | Check of the gate record red | SEC-28 | – (planted line) | yes | L |
| N10-68 | Each local row of §10.3 | The condition holds during the fault and after it | SEC-29 | The check looks only at the end | no (H6: yes) | L+S |
| N10-69 | All paths of the lock list at once with two copies of each worker | No deadlock | SEC-29 | One path takes the row before the gate | no | L |
| N10-70 | All workflows ended at random moments, 100 rounds | Same end state as without | SEC-09 | A timer without a time in the database | yes | L |

## 16. Tests (S10-SEC-…)

The security reviewer writes the binding list before code. GATE = in every gate run, for S10a in every rehearsal; MUT = planted fault must turn it red; KILL = with kills; **EXIT-S = belongs to the exit and is BLOCKED until it ran in staging. +S = not in the exit, but also needs staging:** after a local run the record says "rehearsed, BLOCKED for staging", never "passed".

| ID | Marks | Proves | Cases |
|---|---|---|---|
| SEC-01 | GATE MUT EXIT-S | A restored database is noticed | N10-01 to -03 |
| SEC-02 | MUT EXIT-S | The right backup, whole | N10-04 |
| SEC-03 | GATE MUT EXIT-S | Rights and passwords after a restore; without a superuser | N10-05, -06, -59 |
| SEC-04 | GATE MUT EXIT-S | Taken away stays taken away; erased stays erased, and only after agreement | N10-07 to -10, -22, -71 to -73, -79, -84 |
| SEC-05 | MUT EXIT-S | The outside list and the mark | N10-11, -12, -77, -78, -80, -81, -83, -85, -86, K10-12 |
| **SEC-06** | GATE MUT EXIT-S | **Nothing is sent twice** | N10-13 to -16, -75, -82 |
| SEC-07 | MUT | Good only once | N10-17 |
| SEC-08 | GATE MUT EXIT-S | Starts stopped, goals paused; a person releases | N10-18, -19, -74, -76 |
| SEC-09 | GATE MUT KILL EXIT-S | Temporal can be thrown away | N10-20, -70 |
| SEC-10 | MUT EXIT-S | The old database stays shut out | N10-21 |
| SEC-11 | KILL EXIT-S | Restore with kills | N10-23, K10-1 to -7, -10 |
| **SEC-12** | **EXIT-S** | **Timed restore. Local run: only "rehearsed"** | N10-24 |
| SEC-13 | GATE MUT EXIT-S | Older release on a newer schema | N10-30 to -32 |
| SEC-14 | MUT EXIT-S | Events and histories when going back | N10-33, -34 |
| **SEC-15** | KILL **EXIT-S** | **Timed rollback under load. Local run: only "rehearsed"** | N10-35, -36, K10-8 |
| SEC-16 | GATE MUT | Images and list of parts | N10-37, -38 |
| SEC-17 | GATE MUT | Terraform, checked without an account; nothing reaches an account | N10-39, -41 |
| SEC-18 | BLOCKED until staging (H6) | Who may deploy, and only what is signed | N10-40, -42 |
| SEC-19 | GATE MUT | One program, one login (S02-SEC-58, S03-SEC-58) | N10-50, -51 |
| SEC-20 | GATE MUT | Profiles | N10-52 |
| SEC-21 | MUT +S | Entrance, limiter (S01-SEC-80, S02-SEC-59) | N10-53, -54 |
| SEC-22 | MUT KILL +S | Changing secrets | N10-55, K10-9 |
| SEC-23 | MUT +S | Temporal with sign-in (S03-SEC-59, -62) | N10-56, -57 |
| SEC-24 | MUT +S | Emergency access | N10-58 |
| SEC-25 | GATE MUT +S | Nothing personal in what is sent; ADR-010 gaps 1 to 11 | N10-60 to -62 |
| SEC-26 | MUT +S; N10-65 EXIT-S | Alarms; the backup can really be restored | N10-63, -65 |
| SEC-27 | MUT KILL +S | The monitor is watched (S03-SEC-61) | N10-64, K10-11 |
| **SEC-28** | **EXIT-S** | **Baseline with an agreed load. Local run: only "local measurement"** | N10-66, -67 |
| SEC-29 | KILL +S | Chaos and all locks at once | N10-68, -69 |
| SEC-30 | GATE | All gates of S01 to S09 pass with unchanged expected values, also with split programs | – |

**Demo `make demo-s10`** (local, invented data): goals, a send, an opt-out, an erasure, a stop → the database is lost → restored to a time before all of it → closed → the steps of §6.1 → the opt-out, the erasure and the stop are there again, nothing goes out twice → a person releases. Then the drill of §7.4. The first and the last line on the screen say: **"This is a rehearsal on one computer. It is not staging and proves no recovery time."**

## 17. What a green S10a would mean, and what not

| Exit of the blueprint | Tested by S10a, on one computer, with invented data | Not tested |
|---|---|---|
| "Restore drill passes" | Our steps, their order, their result, also with kills, on plain PostgreSQL 17.12 with a small invented database | Recovery of the managed service; its rights (§5.4); its time; a closed-off network; keys and second account; a real provider's list; that people can do it at night |
| "Rollback drill passes" | The older release works on the newer schema; no event, goal or workflow is lost | That the platform changes containers cleanly; its time; signed images |
| "SLO baseline measured" | **Nothing.** The script works, and we can compare releases | Everything |
| "Deployable staging release candidate" | Images, list of parts, Terraform "checked without an account" | That it can be deployed |

**So S10a leaves the exit open.** Its record is called `S10A_REHEARSAL.md`, not a gate; it has one table with the words "rehearsed" and "BLOCKED: B…", and no row "passed" for the exit. `S10_GATE.md` is written only after S10b.

## 18. Privacy (for the data map of S10)

| Data | Class | Where | Period |
|---|---|---|---|
| Backups | Everything that the database holds, all tenants | S10a: volume of the test. S10b: second account | Test: ends with the run. Staging 7 days. Real data: Q-324 |
| Outside list | IDs, hashes of addresses: personal | Outside the database; the bytes of one file also in `journal_files`, until it is written | Longer than the oldest backup; Q-325 |
| `recovered_touches` | Hash of an address | Database; class `proof` in the erasure catalogue | As suppression (Q-298) |
| Names of people who agreed or decided in a restore | Name, reason | `restore_steps`, `database_epochs`, record of the restore outside | Open |
| Logs, traces | IDs of people, unless replaced (Q-131) | S10a: file. S10b: Q-330 | The map proposes 30 to 90 days; not decided |
| Emergency access | Name of the person, reason, what was read | Outside the database | Open |
| New processors | Cloud, Temporal, telemetry, alarm service | – | One row and one contract each, before real data |

**A person who was erased is erased "in the database now, in the backups when the last old one ends, and again after every restore".** Whether that is enough: Q-324. Until then we never say "deleted everywhere".

## 19. Work packages

One owner per file. No code before the S09 gate is signed, which itself needs the outside tester. (a) = local, (b) = needs §3. **Order: G0; G3 and G6 first, because they change contracts; then G4, G5, G7, G8; G1, G2, G9, G11 beside them; G10; then G12.**

| ID | (a) Local, with invented data | (b) Needs the owner: line of §3 | Owned paths | Needs |
|---|---|---|---|---|
| G0 | Rulings, IDs, ADRs "restore" and "going back", section in ADR-003, data map, runbook texts | **B1**, answers to Q-317 to Q-330, Q-333, Q-340, Q-342, Q-343 | `docs/decisions/S10-*`, `docs/architecture/{ADR_QUESTIONS,S10_*,adr-0NN-*}`, `docs/security/PRIVACY_DATA_MAP_S10.md` | S09 gate |
| G1 | Images, list of parts, scans, comparison of two builds | Registry, signature: B2, B8 | `infra/images/**`, `tests/ci/check_images.py`, rows `sbom` in `Makefile` | – |
| G2 | Terraform with rules and stand-ins, never applied | Plan and apply: B1 to B5, B8 | `infra/terraform/**`, `tests/ci/check_terraform.py` | – |
| G3 | Epoch, check at each connection, outside list, migration 0012 (`database_epochs`, `journal_files`, `journal_entries`, `journal_head`, `tenant_status_changes`, `recovered_touches`, `restored_goals`, `restore_steps`, `schema_compat`), signing, second place, more rights for the auditor role, reading of `journal_head` for app, agent and sender | Storage that nobody can overwrite: B2. **Owner's review of the rights before the merge** | `packages/persistence/**`, the `revenueos-audit` command (S9, path as there), `infra/local/s10-operator.sh` | G0 |
| G4 | Backup and recovery to T on throwaway stacks, checks R3, R4, run without a superuser | Managed database: B2, B4 | `infra/restore/**`, `tests/fixtures/restore/**` | G3 |
| G5 | Steps R5 to R12, comparison with the fakes, change of D1 (mark, `recovered_touches`), the mark in `lock_goal_for_effect` with a wait of 60 seconds, end of approvals, pause of goals, ending of a tenant row | Real provider lists: B16 | `infra/restore/reconcile/**`; trigger of S07 with its author | G3, S07, S08 |
| G6 | `schema_compat`, looser list of numbers in the API, comparison with declared rights, switch for new events, drill | The same with the deployment service: B2, B8 | `role_catalog.py` in `packages/persistence`, `store.py` in `apps/api` (one constant), `tests/failure_injection/test_s10_rollback.py` | G0 |
| G7 | Split relay, role of the worker, entrance, limiter, profile `staging` still refused | TLS name, web firewall: B2, B5. **Owner's review of the rights** | `relay.py`, `dispatcher.py` in `apps/workers`; `infra/edge/**`; a new file for the limiter in `apps/api` | G3 |
| G8 | Changing all secrets on throwaway stacks, emergency access with an invented second person | Secret service: B2. **A real second person: B9** | `infra/secrets/**` | G7 |
| G9 | Gaps of ADR-010, collector to a file, alarms, receiver | Target, phone, people: B10, B11 | `packages/observability/**`, `infra/observability/**`, `monitor.py` in `apps/workers` | G3 |
| G10 | Load script, local measurement, local chaos | **The baseline: B2, B13** | `tests/load/**`, `tests/failure_injection/test_s10_chaos.py` | G5 to G9 |
| G11 | TLS and credential per program against a local server with sign-in; actions per goal; retiring old histories | The service itself: B6 | `temporal_client.py` in `apps/workers`, `docs/runbooks/WORKFLOW_VERSIONING.md` | G0 |
| **G12** | – | **All of it:** building staging, rights test in the first hour, both timed drills, baseline, chaos on the real services, monthly test call. B1 to B11, B13; for H6 also B14, B15 | `infra/environments/staging/**`, evidence | All, and B1 |
| G13 | `make demo-s10`, `rehearse-s10a`, runbooks drilled by another agent | Runbooks drilled by a person: B9. Signature | `docs/runbooks/**`, `docs/evidence/S10A_REHEARSAL.md`; only after G12 `docs/evidence/S10_GATE.md` | All |

**Small enough?** If time is short, leave out G2 and the signature part of G1 until B1 exists; they prove little without an account. **Do not leave out** G3, G5 and G6: they change contracts that later data rest on, and they get dearer with every stage.

## 20. Where this design leaves its sources

| Source | Here | Why |
|---|---|---|
| B row S10 as one stage | S10a and S10b | `AGENTS.md`; Q-319 |
| B §13.5 "reconcile providers before replaying outbound" | Nothing is replayed; approvals are void | A replayed approval is the way to the second mail |
| R §4.6: release the hold after the comparison | The same, but the hold is the platform stop of S07, and roles, stops and opt-outs are applied again first | S07 and S09 did not exist then |
| R §4.6: local dump and restore from S03 on | Not done so far; here with recovery to a point in time | – |
| `DEPLOYMENT_PROFILES.md` §2.3: Temporal managed *or* own | Managed is recommended | §9; Q-322 |
| D-51: API and database are changed together | Would end for deployments beyond this computer | The ruling says itself: only while local. **Still the end of a ruling: Q-336 goes to the owner** |
| OD-12: no old history is ever removed | Unchanged; a proposal to end it (§9) | It was put to S10; the owner decides (Q-343) |
| S9 §9.3: the chain goes on from its last number | After a restore it goes on behind the *outside* last number | Otherwise a number exists twice. **A seam with S09** |
| S7 D1.9 reads only dispatches | Also `recovered_touches`, and the mark of §5.1 | **A seam with S07** |

### 20.1 Seams: what other stages must change

**Agreed between the authors, decided by nobody else.** E1 to E4 and E16 to E18 stand in S07 §14.1 (v0.2.5, with the words of S10 v0.2; what is **new** below comes with S07's next version), E4 to E11 in S08 v0.2.4 and S09 v0.4.1. E12 to E15 are still proposals. **S10 builds all of it, with migration 0012.**

| No. | What | Where | Who changes it |
|---|---|---|---|
| E1 | Rule D1.9 (nobody is written to twice within 30 days) also reads `recovered_touches` (§6.3), **for every purpose, also the exceptions of S08, and also a row for the whole tenant;** it counts for the limits. **New: the row for a tenant is a wait, `closed_for_sends`, and does not end the action; only this row can be ended.** The sender's login may read it | S07 §4.3 D1.9, §4 rights; the change itself comes with migration 0012 | Author of S07 the text; S10 G5 the migration |
| E2 | Actions that were `proposed`, `awaiting_approval` or `authorized` become `requires_human`, reason `restored`; an approval ends with it. **"Again" is refused for every action older than the newest epoch of the kind `restored`** (§6.3) | S07 §7.1 states, §7.4, contract | Author of S07 |
| E3 | The restore command may write a stop with the reason `restored` into `platform_stop_events` and `stop_events`. `source_ref` = epoch and number of the first entry (§6.2). While the restore has an open step, no platform stop is released, and no tenant stop with this reason | S07 §4.1, §8 | Author of S07 |
| E4 | A look-up of everything sent in a period, not only by `operation_key`: `list_sent(from, to)` in the adapter and the fake | S07 §10, `EmailPort` | Author of S07; S08 the same for the calendar |
| E5 | Fetching what came in during a period (Q-287) is also used by the restore; the fake can do it | S08 §1, Q-287 | Me |
| E6 | The auditor role reads the columns for the outside list | S09 §4.2 | Me; owner's review of the rights |
| E7 | The chain goes on behind the last *outside* number, with an entry for the lost ones; `verify` knows this entry | S09 §9.3, §9.6 | Me |
| E8 | "End all sessions of all tenants" and "new secret file" as one operator command | S09 §4.3, §5.2 | Me |
| E9 | A restored end of the last supervisor is refused by I2: it goes to a person; Q-317 | S09 §4.1 I2, §5.2 | Me |
| E10 | The erasure command takes an order from the outside list whose row in the database is gone | S09 §9.2, I3 | Me |
| E11 | All new tables of 0012 get a class in the erasure catalogue, and **every table of every stage the column "in the outside list or not"** (§5.2) | S09 §9.2 | S10 G3 |
| E12 | The public name for the check of `Origin` is a fixed value of the release; still no setting for another host | S06, `revenueos-web` | Me |
| E13 | Three constants in each migration (§7.3) | S05 §8, work package B3 | Author of S05, if agreed |
| E14 | `lock-rights` runs again after each restore | Nothing in S04; only the runbook of S10 | S10 G4 |
| E15 | Warning and end date for copies; **the restore command itself, which deletes first and checks later (J-12)** | `S04_LOCAL_UPGRADE.md`, "Going back"; text of the warning in `RUNBOOK_S04_GOING_BACK_WARNING.md` | **the author of SR-153, now.** S10 changes nothing there. The sentence "the restore command itself stays as it is" in my text is out of date |
| E16 | D1 waits without a fresh `journal_head`; what it never holds up (§5.1) | S07 §4.3 D1, §6 rule 11; `lock_goal_for_effect` of S04 | Author of S07 the text; S10 G5 the code |
| E20 | **New: every refusal means no; `stop_engaged` and `journal_stale`; what a deadline passes over** (§5.1). Must be in before S07's stops are built | `Gateway`, `_effect`, `NotAllowedReason` of S04; S07 §6 rule 11, §8 | **the author of SR-153 the code, at the start of S05;** author of S07 the text |
| E17 | App, agent, sender and monitor may read `journal_head` | Rights of S04 and S07 | Owner's review; S10 G3 |
| E18 | The migration login writes rows of the restore only while `restore_steps` has an open step (§6.2). **New, two exceptions:** ending the row of a tenant, and rows with the source `provider` in `recovered_touches` (§6.3) | Triggers of S07, S08, S09 | Their authors the text; S10 G5 the code |
| E19 | `list_booked(from, to)`; `needs_person` for meetings asked for; reading open and counted meetings anew | S08 §1, §8.3, §8.4 | Me |

## 21. Remaining risks

| Risk | What stands against it | Rest |
|---|---|---|
| A rehearsal is taken for a recovery | Words in the record, N10-67 | People repeat good news |
| Up to about 15 s of opt-outs from our own screen lost if everything fails at once | The owner is told each time | **Open: Q-342** |
| Outside storage away: nothing is sent and no model is asked after 60 s | Opt-outs and stops go on; call after 60 s | A new way to stand still, on purpose |
| A taken-over journal program writes lies into the list | Signature and second place do not help against it; a person agrees before anything is erased | Invented opt-outs and stops would be applied. That is the safe side |
| The journal program hangs and keeps the lock of the round | The lock ends with its session; after 60 s everything waits and somebody is called | A stand-still, not a wrong send |
| After a restore a person must resume each goal | A list with all of them | Work; Q-333 |
| Managed database lets `lock-rights` pass with a warning, and its main login can become any login of ours | First hour of the account; comparison after each step | May overturn the choice of the service (Q-328) |
| One person holds account, restore, release and phone | B9 | Until then every "second person" is a text |
| Whoever controls the account controls everything, also the second one, if both have the same owner | Hardware key, alarm at sign-in | Open |
| The first real restore happens under stress | Commands instead of memory; monthly drill | Open |
| Outside list as a new collection of personal data | Hashes and IDs only | Q-325 |
| Migration 0012 touches triggers of S07 and the chain of S09 | Table §20.1, agreed with their authors before code | The text is agreed; nothing is tried |
| A customer whose only supervisor has left stays stopped | Q-317, for the owner | Open until decided |

## 22. Not checked

- **Tried by the reviewer, on plain PostgreSQL 17.12** (`s10/revprobe/`): the three facts after five ways back; that the last file is unknown in all five; the mark, as one table and one trigger; the entry that lies across T; the numbers that start again; the operator steps without a superuser; N on a newer schema. For v0.2: announcing before writing, with kills and copies; two journal programs with and without a lock; the exact bytes in the announcement; what the present gateway makes of a new reason.
- **Tried by nobody:** a power cut; the mark written on the connection that holds the lock; the new beginning after "lost for good"; ending the row of a tenant; signatures and second place; applying the whole list by ID with the migration login and its triggers; the states of §6.3; pausing goals; the journal's 15 seconds; `journal_head` under load; the list of new rights from the release file; Temporal thrown away with the drafts S07 and S08; the entrance in the same task.
- The numbers N10-24, N10-35, N10-66 need a machine of their own; this shared computer has no room for them now.
- **S05 to S09 are drafts.** Table names and columns of theirs can still change. I read S05 only where the others name it.
- **Not reachable from here** (the network of this session does not allow the hosts): `docs.aws.amazon.com`, `www.postgresql.org`, `docs.temporal.io`. What rests on them is marked (search) or (unchecked):

| Question to be read up before code | Source |
|---|---|
| Does recovery on RDS change the timeline and keep the system identifier (plain PostgreSQL: yes, T), and may our logins read them? How late is the newest restorable time? | RDS user guide, "Restoring a DB instance to a specified time" |
| May the main login change the rights of built-in functions? Is version 17.12 or a later 17 offered in the region (Q-41)? | RDS for PostgreSQL, `rds_superuser`, release calendar |
| Do containers of one Fargate task share the internal address? | ECS, task networking |
| How narrow can a credential of the managed Temporal be? What are its promises for loss and duration? | Temporal Cloud, access and SLA |
| Can storage be protected so that not even the account's main login can delete? For how long? | S3 Object Lock |

## Appendix A: answers to the review of v0.1 (`REVIEW_S10.md`)

| Finding | Answer | Where |
|---|---|---|
| **J-01** two ways back not noticed | Accepted: the database knows the last file by number and hash; the write position is gone. **Different:** the file is announced before it is written, so no exception is needed for a crash in between | §5.1, N10-01, -02, K10-1 |
| **J-02** an old copy sends at once | Accepted: `journal_head`, 60 seconds. With the author of S07: it is a wait at the place of the stops, and it never holds up storing a result, money, deadlines, a rejection | §5.1, N10-13, -77 |
| **J-03** list cut off, forged | Accepted, all six points | §5.2, §6.1 R1 and R6, N10-11, -73, -78 |
| **J-04** "after T" | Accepted: all entries, by ID; for the journal too: rows without an entry | §5.2, §6.2, N10-71 |
| **J-05** the end is always a hole | Accepted: "tail". Closed only by the provider's complete list | §6.1 R11, §6.3, N10-15 |
| **J-06** missing in the list | Accepted: goals come back paused; hash of an erased contact; shortened periods; hold without its reply; a class for each table. **Also found:** a suspension leaves no row today, so it gets one | §5.2, §6.3, N10-76, -79 |
| **J-07** states that moved on | Accepted, each row. `awaiting_approval` is paused with `running` as its way back, because a resume into it is not allowed | §6.3, N10-75, S08 §3 K |
| **J-08** numbers start again | Accepted: epoch and entry number together; one fact has one entry for ever | §5.2, §6.1, §6.2, N10-72 |
| **J-09** the check during a recovery | Accepted, both parts | §5.1, N10-01 |
| **J-10** who applies the list | Accepted: migration login, only with an open step; table. Its other work needs no restore (author of S07) | §6.2, N10-74 |
| **J-11** a warning instead of a refusal | Accepted | §5.4, N10-59, Q-328 |
| **J-12** today's restore command | Not here: the author of SR-153 | E15 |
| **J-13** going back | Accepted: list from the release file; own number unless a test run is named; all programs look at the number | §7.1 to §7.3, §7.5, N10-31, -32 |
| **J-14** rehearsed or proven | Accepted: mark +S, `rehearse-s10a`, `S10A_REHEARSAL.md`, other words | §10.1, §16, §17, G13 |
| **J-15** decided without saying so | Accepted: Q-342 and Q-343 are new; Q-333, Q-336 and Q-340 go to the owner; Q-316 belongs to S07 | Decisions, §2, §5.3, §9, §12.3 |

**My own six points** from the work on S08 and S09: approvals waiting at T (§6.3), the logins with the shared form (§5.4), agreed seams (§20.1), no release of any platform stop during a restore (§6.1), the entry `lost` in the chain and the cause `restored` (§6.2), Q-316 (§12.3).

## Appendix B: answers to the second look (`REVIEW_S10.md` §7)

| Finding | Answer | Where |
|---|---|---|
| **P-01** two journal programs close a healthy database | Accepted: one row lock over the whole round, second look. **Added:** mark and `gone_back_at` are written in the transaction that holds the lock | §5.1, N10-80 |
| **P-02** a reason the gateway does not know becomes a yes | Accepted: every refusal means no; `stop_engaged`, `journal_stale`; what a deadline passes over. **Added:** the order, if several hold. Code at the start of S05 | §5.1, N10-85, E20 |
| **P-03** announced file cannot be made again | Accepted: exact bytes with signature. **Added:** never more than one announced | §5.1, N10-81 |
| **P-04** nobody can end the tenant row later | Accepted. **Added:** the addresses of the late list come in with the same act; one row for each cause | §6.3, N10-82 |
| **P-05** second place | Accepted, all four points. **Added:** the new list begins with everything the database still has | §5.2, §12.3, N10-83 |
| **P-06** `tenant_status_changes` | Accepted, all four points | §5.2, §6.2, N10-84 |
| P-07, P-08, P-13 | S08's; they come with its next version | – |
| **P-09** a short gap of the mark | Accepted: nothing recorded, look again after 60 seconds | §5.1, N10-86 |
| **P-10** `goal.paused` does not fit | R7 writes no event; new table `restored_goals`; every way back to `awaiting_approval` becomes `running` | §6.3, N10-76 |
| **P-11** the tenant row ends actions | Accepted: a wait, `closed_for_sends`, shown at the draft | §6.3, E1 |
| **P-12** power loss | Accepted: `fsync` of file and folder, then `written` | §5.1, K10-12 |
| `ended_at` (S07 v0.2.5) | Only for the row of a tenant, as a CHECK | §6.3, N10-82 |
