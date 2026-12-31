# Revenue OS: S10 design, operations and hosting (draft v0.19)

- **Date:** 2026-12-31. **Status:** draft, design only. No code, no cloud account, nothing provisioned, no paid service. v0.2 answers the review `REVIEW_S10.md` (J-01 to J-15), appendix A; the reviewer said yes to it with conditions. **v0.3 brings these conditions in (P-01 to P-06, P-09 to P-12);** appendix B; the reviewer said yes to it (`REVIEW_S10.md` §8). **v0.4: SR-158 (a copy is checked before anything opens it), V-07 (the alarm after an opt-out), V-02 for new logins;** appendix C; the reviewer said yes with one condition (`REVIEW_S10.md` §9). **v0.5 brings it in (X-05, X-06), and one relay until its count comes from the database (SR-160);** appendix D; the reviewer said yes (`REVIEW_S10.md` §12). **v0.6: the outside list carries the new orders of S09 for one person;** appendix E; the reviewer said yes with one condition (`REVIEW_S10.md` §14), the security reviewer no to E23 as written, and yes with conditions. **v0.7 brings all of them in (X-20): who may erase again after a restore, and when;** appendix F. **v0.8: a whole goal that had been erased is ended and erased again in R6;** appendix G; the design reviewer said yes with two conditions (`REVIEW_S10.md` §15), the security reviewer yes to the smaller form (their report, sections 9 to 11). **v0.9: a step of the restore writes no event and leaves every version as it is; a trigger on `goals` holds the restore command to two changes; X-25 to X-33 are in;** appendix H. The old versions are kept beside this file. The design reviewer said yes to v0.9 with two conditions (`REVIEW_S10.md` §17) and added three points (§18). **v0.10 brings them in (X-34 to X-39): what R8 leaves behind is found and finished in R11, and nothing that needs a first event is made by the restore;** appendix I. The design reviewer said yes to v0.10 with two conditions (§19). **v0.11 brings X-41 to X-44 in, the security reviewer's six conditions on fetched messages, a number that shows what a restore left open, and a table of all triggers with what they may read (§20.2);** appendix J. The design reviewer said yes to v0.11 with conditions (§21). **v0.12 brings them in (X-49, X-50, X-52, X-53): a fetched message that is newer than our request is not stored; the policies and the functions with the owner's rights stand in tables of their own (§20.3);** appendix K. The design reviewer said yes to v0.12 with two conditions (§23). **v0.13 brings them in (X-57, X-58), and X-59, X-60: after a second restore the questions go back to the beginning of the first one; the policies for writing stand in a table; the security reviewer's yes to the fetched messages with its conditions; and no route out for the code that reads sources (§11.5);** appendix L. The design reviewer said yes to v0.13 with two conditions (§24). **v0.14 brings them in (X-63, X-64), and X-65 and X-67; a customer whose opt-outs may be missing stays closed for sends until the gap is closed or the owner decides, never only for 30 days; three more planted cases and two limits of the security reviewer on fetched messages; and Q-344, a package of its own for mail and calendar;** appendix M. The design reviewer said yes to v0.14 with two conditions (§25). The security reviewer has read all of v0.14 and said yes to it as the base, with F10-1 to F10-8 (section 19 of their report). **v0.15 brings both in: a list of keys by epoch; what turns up after the restore still counts, and frees nothing; each closed customer has a gap of its own (X-68, X-69);** appendix N. Both reviewers said yes to v0.15 with conditions (§29; section 20 of the security reviewer's report). **v0.16 is a small version and brings them in: what only refuses is carried out also from a file that is found late (F10-9); a late run also for a customer that the owner has opened (X-72); a gap that is never without an end (X-73); passwords only in one form (F10-10);** appendix O; both reviewers said yes (`REVIEW_S10.md` §30; section 22 of the security reviewer's report). **v0.17 brings in their last sentences (X-76, D1, D2);** appendix P; accepted by the coordinator, who asked for no further reading. **v0.18 answers two questions of the author of S07 about a found file: a stop of the whole platform, and a hold that a person has already answered;** appendix Q; ruled by the coordinator, open to the owner's objection; the design reviewer said yes (`REVIEW_S10.md` §32). **v0.19 brings in X-85 to X-87: every late stop counts, a suspension has a later act of its own, and a hold is not made twice;** appendix R; accepted by the coordinator, who asked for no further reading. **S10 rests now until it is built.**
- **Belongs to it:** `S10_DECISIONS.md` (Q-317 to Q-344). § numbers refer to this file unless another is named.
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
| More than one copy of a worker as a performance goal | No load model yet (Q-326). Two copies run in the drills only to show that it is safe. **The relay is the exception: one process, until its count comes from the database (§11.2, SR-160)** | After the first measurement |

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
| **B9** | **A second person** who is not the owner and not an agent: approves deployments and restores with the owner, runs the runbooks, takes part in emergency access. **Open with it: who holds the key that signs the notes of the copies (§5.3), and who decides about copies after that key was stolen** | Every drill of the exit; Q-317, Q-323; before real data | Unknown |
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

**1. Quick look: three facts about the cluster.** Table `database_epochs` (no tenant, insert only, only the migration login writes): `no`, `kind` (`installed`, `restored`, `moved`), system identifier, timeline, number (OID) of the database, `by_name`, `reason`, `at`, **and for `restored` the number of the platform stop that R10 pressed (`stop_no`, CHECK: filled for this kind, empty for the others).** The newest row must fit to the cluster that answers.

**The row `installed` is written by the operator command of the first installation, never by a migration** (X-25). If 0012 wrote it, a copy from before 0012 would get in R4 a row that fits, and R6 would stand still. The command writes it only into an empty table, and only if `restore_steps` is empty too (*my addition*).

- Every program checks this at its start **and at each new database connection.** No fit: refusal `database_not_released`, exit 3; the API answers 503, and the monitor starts nothing.
- **It also refuses while `pg_is_in_recovery()` is true** (J-09). The timeline is read with `pg_walfile_name(pg_current_wal_lsn())`, which gives an error during a recovery; `pg_control_checkpoint()` would still show the old one, and a connection opened then could write after the recovery had ended (T).
- A login without rights may read all three (T, plain PostgreSQL; RDS is open).
- **"There is no row at all" has two answers, and both are the safe side** (X-25):

| Who asks | "No row" counts as | Why this is safe |
|---|---|---|
| A program at its start and at each connection | Refused | Nothing runs on a database that nobody has released |
| "Is the restore over?" (release of a tenant stop, an order that is left over) | Not over, refused | The stop stays, nothing is erased |
| The migration login in R5, R6 and R7 (§6.2, §6.6) | "Does not fit", so it may go on | It still needs its open step, in R6 also the agreed list, and no program runs |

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
- **A trigger on `journal_files` allows exactly one change:** `announced` to `written`, by the auditor or, in R5, by the owner of the tables. It changes only `state` and `content` and never goes back (U; until v0.14 only the CHECK and the policy stood here).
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

- **The program first locks the row of the newest epoch in `journal_head`, `FOR UPDATE NOWAIT`, on a connection of its own, before it reads anything, and holds it to the end of the round.** Not free: it skips the round. **"Not free" is only the database's own answer "lock not available" (55P03). No row at all is an error, `journal_head_not_seen`, with a call, never a reason to skip** (X-57): `FOR UPDATE` is held to the policy for UPDATE too, and if that is missing, the row is simply not there, without an error (U). The program would skip every round, the mark would grow old, all sends would stop, and nobody would see why. So whoever writes a row into `database_epochs` (first installation, R10, `moved`) writes the first row of `journal_head` in the same transaction. With one lock over the whole round: 0 of 24 (T). It is a row and not an advisory lock, because the auditor login has none. No other program may lock this row, no foreign key points to it, and the plain reads of D1 do not wait for it.
- Announcing and `written` are commits on a second connection. **The mark and `gone_back_at` are written only on the first one, in the transaction that holds the lock.** If the lock was lost, this write fails too, and nothing is claimed (my addition, U).
- **Every UPDATE of the journal program and of the restore on these tables counts its rows; 0 is an error** (*mine,* for the same reason).
- `gone_back_at` is set only after a **second full look,** in the same round, with the same result.
- The calls outwards have a limit of 10 seconds together, less than the login's limit for an idle transaction. A program that hangs loses the lock; meanwhile the mark grows old, and the monitor calls.
- *What this does not cover:* two **databases,** a copy and the original. If the copy fits and writes first, the original is the one that is closed when it comes back (T, 8 of 8). One of them must be; a person decides which.

**3. The mark: no fresh comparison, no effect** (J-02). An old copy would otherwise send an approved mail within a second, long before anybody looks. Table `journal_head`, one row per epoch: `epoch`, `file_no`, `sha256`, `seen_at`, `gone_back_at`. The journal program sets `seen_at` after each round in which list and database fit; a trigger takes the database's clock.

- **Sends, bookings, tools and model calls wait** if the row of the newest epoch is missing, if `seen_at` is older than 60 seconds or in the future, or if `gone_back_at` is set. Reason `journal_stale`. **It does not wait for the second place** (§5.2); that one calls by itself. D1 checks it for dispatches, `lock_goal_for_effect` for the rest, in the statement after the locks. It is a plain read and takes no lock.
- **It is a wait, like a pressed stop, at the same place in the rules (S7 §6, rule 11).** It ends nothing by itself: D1 refuses, T1 is rolled back, the action stays `authorized`. The denies before it still count.
- **It never holds up:** opt-out, suppression, hold; pressing a stop, pause, cancel; ending a role, a session or a person; withdrawing or rejecting an approval; **storing the result or receipt of a call that had started (T2), looking one up, settling money, deadlines;** signing in, reading, taking in webhooks, recording refusals.
- **Every refusal means no** (P-02). Today `run_tool` knows two reasons and lets the tool run at any other (T, code of `4007ba7`). The gateway gets one fact, "refused, with this reason", and no reason it does not know can become a yes. This is a condition for S07's stops too, and it is built early, at the start of S05, by the builder of S04.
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
| Opt-out, suppression, hold, end of a permission | S07, S08 | Tenant, hash of the address, kind; **for a hold also provider and event ID of the reply that caused it** (§6.2, X-44) |
| Stop pressed: tenant, connector, platform | S07 | Number, scope |
| Suspension of a tenant | S04 | Tenant. **Today it leaves no row of its own** (C), so 0012 adds `tenant_status_changes`, insert only, filled by a trigger on `tenants`, **only if `status` really changes.** 0012 itself writes one row for each tenant that is suspended then (P-06). Only suspensions become entries |
| End of a role, of a person; connection closed | S09 | IDs |
| Webhook key or connector withdrawn | S08 | IDs |
| **A connector for what comes in was started** (F10-3) | S08 | Tenant, connector, provider; no key. **The only entry that gives something, so it is never applied.** R8 only reads it (§6.3) |
| Request of a person taken in; erasure order and its rows | S09 | Order, **its scope, its first cause** (`retention`, `request`), table, row ID, **and whether it was carried out;** **for a contact also the hash of the address,** so that the import refuses it (J-06). **For one person in one goal: goal, contact, hash of the address, and which part is done** (`texts`, `meeting`), so that the marks on the thread come back |
| **An order waits for a meeting** | S08, S09 | Order, meeting, the stored start |
| **A person closes a meeting as not counted** (`meeting_closures`), **with the reason `erasure` or `doubtful`** (X-38) | S08, S09 | Meeting, reason, the order if there is one, the ID of the person who closed it. *Why `doubtful` too:* otherwise the meeting would be open again after a restore and might be counted |
| Rule that shortens a period (J-06) | S09 | Class, days |
| Start of a send or booking | S07, S08 | Action, `operation_key`, hash of the address, goal |
| Last hash of the record chain | S09 | Number, hash |

Every entry has `epoch` and `entry_no`, and `source` and `source_id` (table and row). The database notes them in `journal_entries (source, source_id, epoch, entry_no, file_no)`. **A row that a restore writes from an entry is noted under the number of that first entry and gets no new one.** So one fact has one entry for ever, and a second restore presses a stop once, not twice.

**Not in the list, on purpose:** pause, cancel and end of a goal. Instead all open goals come back paused (§6.3). **What never goes in:** names, addresses, texts, and everything that *gives* a right (the start of a connector is named, but never applied): approvals, roles, releases of stops, permissions, longer periods for keeping data. Its loss is an annoyance; giving it back without a person would be a danger.

**So that nothing is forgotten:** the file with the erasure class of every table (S9 §9.2) gets one more column: "in the list" or "not, because …". A table without it stops the build.

**How.** The command `revenueos-audit` of S09 already reads the record tables with its own login (`revenueos_auditor`) and writes the last hash into a file outside. S10 gives it a second, faster task, every 15 seconds (U):

1. Take the lock of the round and compare (§5.1). No fit: write nothing. While the database is not released (no fitting epoch), write nothing either.
2. Look for new rows: **rows that have no entry yet,** never "numbers above the last one" and never by time (J-04).
3. Announce, write, set `written`. Each file: epoch, number, time, hash of the file before it, the entries. It appears under its final name only when it is whole.
4. **At least one file a minute, also an empty one.** Otherwise nobody can tell "nothing happened" from "nobody wrote".
5. Set the mark, which ends the round. Then tell the second place number, hash and time of the last file.

**Against cutting and forging** (J-03). A chain of hashes alone shows only a file missing in the middle. Cutting off the end, leaving out one opt-out and computing everything again, or adding an invented erasure order was not noticed (T).

- **Every file is signed.** Only the journal program has the private key. **The public ones stand in a list of keys by epoch, outside, beside the notes of the second place** (F10-1): epoch, public key, number of the first file.
  - **A file is checked only with the key of its own epoch.** A key counts from its first file to the one before the next entry. So after a restore the files of both epochs can be checked, and a key that was stolen in the old epoch signs nothing in the new one.
  - **A new key is entered only by the restore command in R4, or by the operator after a leak, and the owner agrees to it by name** (from B9 on a second person too). The identity of the journal program may not write this list. *After a leak in the middle of an epoch* the new entry names the same epoch and a later first file. Which files of the stolen key count, a person decides by the notes of the second place.
  - The first key is entered in the same way when the list begins. The file of the release no longer names it. An entry of a restore that was given up is marked as withdrawn, never taken out.
  - *If the list of keys is lost,* the outside list counts as lost (below). *Limit:* the place cannot know that the name is really the owner's.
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

**If the list is lost for good, or does not reach the second place's number** and the rest cannot be found: the database stays closed until two things are there. (1) Every tenant is closed for sends, by a row with the cause `list_lost`. **It never ends by time** (§6.3). (2) A written decision of the owner, before anybody signs in, that deletions and opt-outs may be missing, and what is done about them. **This decision ends the row of a tenant only if it says so and names the gap of this row.** If the missing files turn up later: §6.3, "What turns up after R12".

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
- **A copy is checked before anything opens it** (SR-158, low). Whoever loads a dump, or starts a cluster copy, runs what is in it, with the highest rights, before any check of the content can see it. So:
  - With each copy the tool makes a **note:** environment, database, time, name, size and SHA-256 of every file. **Every single file that is stored beside the copies gets a note of its own** (X-05): each write-ahead file, and also the small files that are no log, a history file for each timeline and a label for each backup. Otherwise a good copy would be refused because of a file without a note.
  - The note is **kept apart from the copy,** where whoever can write the copies cannot write. Before real data it is **signed,** with a key that whoever makes or stores the copies does not hold. **Local tests sign from the first day, with a test key,** so that the check of the signature is tried too. A note that lies beside its copy proves nothing: whoever changes one changes the other.
  - The restore refuses a copy without a note or with a wrong one, before it opens it (§6.1, R1a). **There is no switch to skip this.**
  - *What stays:* the note proves that the copy is the one we made, not that the database was clean at that time.
- **The note lives as long as its copy** and carries the same end date. When a copy is deleted, the copy goes first and the note after it. Several copies can need the same write-ahead file; it goes with the **last** of them, and its note after it. If the program ends between copy and note, a note is left alone: the next run clears it, and `backup_old` never counts it. The note holds no content of the database.
- **A lost note means that the copy cannot be used.** Nobody makes a new note for an old copy: it would only prove what the file is today. So `backup_old` counts a copy only if the copy is there and its note can be fetched from the place kept apart and fits. Then the finding comes while a new copy can still be made, not at the restore.
- **The key for checking** is kept as long as the last copy that was signed with it. After a change of key old copies stay usable. *That differs on purpose from the outside list,* where a file signed with an old key is refused (N10-11). If the key was stolen, a person decides whether its copies may be used, and a new copy is made at once.
- **Two limits.** (1) *Staging:* the managed database makes and restores its own backups; we cannot put a note on them. There only the rights in the account and the copy in the second account protect them. A dump of our own falls under the rule there too. (2) *Today's local copies* (`before-*.dump`) have no note. **Accepted by the orchestrator for invented data on the owner's computer.** Before real data S04's restore script needs the same check (§20.1, E21).
- **What else belongs to a backup:** the digest of the images, the settings, the policy files, the numbers of the migrations. One file per release holds them (§7.5). **Never in it:** secrets.
- **Copies nobody thinks of.** `infra/local/.state/before-*.dump` on the owner's computer hold everything from before each upgrade, without an end date. The same is true of logs that a CI run stores. For real data both would bring erased people back. S10a gives such a copy an end date in its name (30 days, **a proposal;** for real data a lawyer's question), `make upgrade-status` names the expired ones, **and only the owner deletes them.**

### 5.4 Rights on a database without a superuser (Q-328). **To be tried first**

Our rules on rights rest on steps that only a superuser can do:

| Step | What it does | Without a superuser |
|---|---|---|
| `lock-rights` (SR-153) | Takes 16 built-in functions for advisory locks away from everybody and gives two of them back: the exclusive form to the owner and app, the shared one to app, from S07 on also approver and sender, from S08 on the inbound worker (lock list v0.15) | **It does not refuse, it only warns** (T, plain PostgreSQL): the answer is `REVOKE`, the exit code is 0, and the right stays open to everybody. Only the comparison afterwards notices it. RDS: not tried |
| Large objects | Takes the three functions away that write outside every table | The same |
| `CREATE ROLE`, attributes, limits | Our logins | **Not as written** (T): `s02-operator.sh` stops at `NOSUPERUSER`, which only a superuser may even say; `s03-` and `s04-` refuse, because PostgreSQL makes the creator a member of each new role. **So on such a service the main login can become any of our logins,** also approver and sender. **It can become the migration login too, and then a condition of E23 (nobody can become that login) does not hold** |
| Compare with the reviewed catalogue | Reads only | Possible |

**Why it matters:** the gates rest on it that only the logins of the lock list may take an advisory lock. Without it, any of our programs that was taken over could hold back all effects and suspensions of a tenant. And the separation of the logins (S07 to S09) then rests on one main login.

1. **S10a, local (U):** run every operator step as a login that may make roles and databases but is no superuser. **A warning counts as a failure, and after each step the comparison runs;** no step is believed because it ended without an error. The list of the steps that fail or warn is the result. This is a model of a managed database, **not a proof about RDS.**
2. **S10b, first hour of the account, before anything is built on it:** the same list on the real service.
3. If `lock-rights` or the separation of the logins fails there, the choices are: another managed service, a database that we run ourselves (more work, more risk), or accept it with a finding and an own limit on sessions. **The security reviewer decides, not the author** (Q-328). Their criterion stands already, the decision comes after the first hour:
   - *Functions for advisory locks that stay open to everybody:* not acceptable.
   - *A main login that can become any login of ours:* only if no program and nobody in daily work holds it, it is used only with a hardware key (from B9 on with a second person), every use is recorded out of the account's reach, and the catalogue is compared after each use.
   - Otherwise a database that we run ourselves, with a finding of its own, or another service.

**After every restore and every new version of PostgreSQL** the steps run again, in this order: roles, `lock-rights`, purge right (D-37), then the comparison. A physical copy brings the rights along; a dump brings no roles at all (search), but it does carry changed rights on built-in functions (T). One from before `lock-rights` does not have them. In both cases the comparison decides, not what we expect. PostgreSQL is raised together with this step: the comparison names a function that a new version brings (S4 §24.1).

## 6. The restore

### 6.1 The steps (Q-331)

T = the moment to which we go back. "Gap" = the time between T and the moment when the old database stopped. "Tail" = the time between the last file of the list and that moment. **"Oldest T"** = T; but if an earlier restore had not reached its end, the earliest T of these (X-58, §6.3). **Every question to a provider starts from the oldest T,** and so does the lower bound for fetched messages. One command, `revenueos-restore`, leads through the steps, writes down each with its time, and goes on where it stopped.

| Step | What | Goes on only if |
|---|---|---|
| R0 | **Stop the old world.** All programs down; the logins of the old database closed; write down when. If it cannot be reached: withdraw the keys at the provider, so that nobody can send with them; then that moment counts as its end | The old database accepts no login of ours, or a person signs that it cannot be reached and the keys are withdrawn |
| R1 | Choose T **and fix the copy, by name and time.** Check the list: every signature **with the key of its epoch (§5.2),** no gap, **and it reaches the number in the second place.** **Compare the clock of the record outside with that of the server which will hold the database: more than 60 seconds apart, and the restore stops** (again in R2, against the database itself). Start the record of the restore: a file of its own beside the list, not in it. **Look there for restores that had begun before T and had not reached R12 at T, and note the oldest T** (X-58, X-63) | T lies within the backup; the list is whole. Otherwise §5.2, "lost for good" |
| **R1a** | **Check the copy** (§5.3). Bring it, with its write-ahead files, into the closed-off place; compare it *there* with its note from the place kept apart; then open exactly these bytes. **The note must be the one of the copy that R1 fixed:** an older copy with its own good note would fit too. **During the restore PostgreSQL fetches write-ahead, history and label files only from the closed-off place, where they were compared, never from the store** (X-05). One that is missing there stops the restore. If that place cannot be reached, wait or stop, never go on without the note | Every file has its note, every note fits, it is of this environment and database **and of the copy fixed in R1,** and there is no file more than the notes name. Otherwise nothing is loaded and nothing is started |
| R2 | Restore into a **new**, closed-off place: no way to a provider, to Temporal or to the internet | The database answers, **and the epoch row does not fit the cluster.** The command always builds a new cluster or a new timeline, so this must be so. If it does fit, the command stops, says "This database looks like the running one. The restore is built again", throws this copy of the cluster away, and builds it anew (§5.1 names the two ways in which it would fit) |
| R3 | **Check:** checksums; number of the migration; markers with known hashes; rows per tenant against the last sign of life; FORCE RLS and the A-07 checks; tenant numbers | All equal. This is also the check "the right data for the right customer" (threat model B13) |
| R4 | **Rights and passwords:** steps of §5.4; missing migrations (**none of them writes a row into `database_epochs`,** §5.1); **new passwords for every login, only in the form of §6.6 (F10-10), and a new key for the journal program, entered in the list of keys and agreed by the owner by name (§5.2),** because an old backup brings back old ones, also one that was changed after a leak. **Then the first row of this restore in `restore_steps`, with T and the oldest T** (X-58) | Comparison without a difference, **the triggers among them (§6.6)** |
| R5 | **Apply the whole outside list,** every entry by its ID, never by time (§6.2). A file that was `announced` at T and stands outside with the same hash becomes `written`; with another hash: stop, a person looks. **The last act of R5, after every other entry: search in the copy what each order will erase, and which meetings R6 will close** (§6.2). **An entry from before T that this copy should have and does not have is marked** (F10-6, §6.2) | Every entry has a result |
| R6 | **Show what would be erased again:** the orders of the list and what the daily clean-up would take; numbers per table and tenant. **Orders without a decision in the database stand apart.** A person agrees to exactly this list (its hash). **An order for one person shows goal and contact by ID, and that the others stay.** **A goal that had been erased as a whole and is not over at T is shown apart: R6 ends it first (§6.2). So is each meeting that R6 will close as "not counted".** **Only orders with the cause `restored` stand in this list;** what the daily clean-up would take is shown beside it and not erased now. Then erase, only what the erasure catalogue of S09 allows, **with the migration login, by the rule and in the order of §6.2.** R6 comes before R7 and R8 | Agreed, with name; 0 rows open, **but for the orders that may be left over (§6.2), each named.** Searched with the marked names of the drill |
| R7 | **End what is good only once** (§6.3): sessions, sign-ins, step-ups, approvals, open actions. **Pause all open goals,** each in a transaction of its own with one row in `restored_goals` (§6.3) | 0 open; **no goal that R6 had to end is still open** |
| R8 | **Compare with the providers** for the gap and the tail (§6.3): what was sent, booked, received; every open or counted meeting anew. **For meetings R8 only stores the facts of the calendar;** the meeting worker draws the conclusions in R11. **For what came in R8 only asks whether the provider can give a complete list. It stores no message** (X-35); a tenant without such a list gets the row `replies_unknown`, **and so does one whose list shows a connector that this copy does not know (F10-3).** **For each customer it stores the number of meetings in the calendar that this database does not know,** and ends an older row of this kind (X-60). **If the oldest T is not T, every tenant gets the row `replies_unknown` now;** R11 ends it when the whole time has been fetched (X-58) | Every send is assigned, or its tenant stays closed for sends |
| R9 | Empty Temporal, new namespace (§6.4). **Then compare the catalogue a second time, right before R10, and read the log of the migration login** (§6.6) | 0 workflows; **comparison without a difference, and no statement that no migration made.** Otherwise the restore is built again from R1 |
| R10 | **Press a platform stop of this restore, always, with the reason `restored`,** also if another one is open; its number goes into `restore_steps` in the same transaction, so a second try finds it. Read it back. Then in one transaction the new row in `database_epochs`, **which names this stop,** the first row in `journal_head`, and the last file of the list as known. Only now can programs start | The stop is read back; the epoch row fits |
| R11 | Start the programs, the journal program first. Signing in, reading, pausing, opting out work. **No model call, no tool, no send.** **What R8 could not do is done now (§6.3): the messages from gap and tail come in by the login of the ingress; the meeting worker works on the open facts; the second half of every opt-out, hold and stop is made.** For each order for a whole goal that was approved but not carried out the screen of the restore says: **"This goal was to be erased. Cancel it first. If a new message has come in meanwhile, you will be asked once more before it is erased"** (X-29, X-41: a fetched reply is not named in the old order, so a normal new order is needed) | **(1) The last request for this tenant and provider, recorded at least 300 seconds after the public way in was opened (X-59), got a complete list from the oldest T on, and nothing in it that is older than the request was new to us (§6.3, X-49); or the provider cannot give it, and the tenant has the row `replies_unknown`, **which then stays (§6.3).** (2) Every opt-out, hold and stop, from the list or fetched, is settled. (3) No active tenant has an open fact (§6.3), and each fetched message is worked on or waits for a person behind its hold. Only then is the shown number of meetings right. What belongs to a suspended tenant does not hold up (3); it is named to the owner.** The monitor has made a full round without a new finding that nobody has looked at. **The screen shows the owner, for each tenant that stays closed for sends, what is missing: which provider, from when to when, and why; and the price: this customer gets nothing sent until the owner decides, also after 30 days. It shows the oldest T and where it comes from, the database or the record outside; and each entry `fetched` whose request nobody finds (§6.3); each marked entry of R5 (F10-6); each person whose sign-in is held, with the reason (F10-4).** **The owner has read what may be lost,** with the tail as "opt-outs between … and … may be lost", and has decided |
| R12 | **A person releases the platform stop** with the operator command of S07, with name and reason. **Before and directly after it the log of the migration login is read once more (§6.6); a find after it presses the stop again** | R0 to R11 are closed. From B9 on: a second person agrees |

**R7 must come before R10.** A step-up confirmation whose use was lost would otherwise be good once more, if somebody were very quick.

**Between R10 and R12 there is no new kind of state:** it is the platform stop of S07, which already keeps model calls, tools and sends back, and already needs a person. S07 takes a platform without any row as stopped; a restored one *has* rows, perhaps with a release that is too old. So R10 always writes a new stop. While `restore_steps` has an open step, the database refuses to release **any** platform stop (S7 §14.1).

**A tenant stop with the reason `restored`** is released by a person of the tenant, through a program login, and that login cannot read `restore_steps`. So its trigger asks whether the restore is over (§6.2), and reads only `database_epochs` and `platform_stop_events`. During R5 to R9 the epoch row does not fit; from R10 to R12 the named stop is open: refused both times. After R12 a person can release it, with the usual confirmation. **A look that fails refuses.** Both reads are already in the drafts: the first in §5.1 for every program, the second in `S07_DECISIONS.md` 4.3 for the approver; both wait for the owner.

**The files go on behind the last *outside* number, in the new epoch** (J-08). Numbers in the database start again after a restore (T: stop 41 in the old one, the next stop was number 2). So nothing outside is named by such a number alone, always by epoch and entry.

**What the owner gets told,** always: from when to when data is lost, how long the tail is, how many requests got the answer "accepted" and are gone (from the access logs, if they survived), which tenants stay closed and why.

### 6.2 Taken away again, not given again (Q-332)

**The rule of R5: all entries that the list still has, by ID** (J-04). An entry has the time at which its transaction began, the recovery cuts by commit; "every entry after T" lost an opt-out that lay across T (T). For each entry: does `journal_entries` know epoch and number, or is the row itself there (random ID; for a running number, as at stops, number and time together, because numbers start again)? Then nothing, whatever became of it later. Otherwise the action of the table, and the new row is noted under this entry.

**A step of the restore writes no event and leaves the version of every thing as it is** (X-30). This counts for goals, meetings, actions, inbox items and whatever a later stage gives a version. *Why:* the relay delivers an event with version n only if it has delivered n−1 of the same thing. A version without its event would put the next event aside for good. And the policy for events refuses the migration login in any case. §6.3 has the places in the code. **And whatever would need a first event is not made by a step of the restore** (X-35): the next version would miss it in the same way. The table "What the restore makes new" below goes through all of it. A trigger that asks for "one version more at every step" must let the steps of the restore pass; S07 and S08 have none today.

**Who does it** (J-10): the migration login, no program. The triggers let it write rows of the restore **only while `restore_steps` has an open step.** That holds for the rows below and for the reason `restored`; its other work, above all pressing the platform stop and the stop of a suspension (S07), needs no restore.

**Entries that look wrong are applied and shown** (F10-6). Every row that was committed a while before T is in the copy. So R5 marks each entry whose time lies more than 5 minutes before T (mine; as for the two clocks) and whose row the copy does not have. It can be a very long transaction, or an entry that a taken-over journal program invented: the end of a role, a suspension. It is applied all the same, because that is the safe side, and a person sees each one in R11, before R12.

**What the restore makes new, and whether an event is missing** (X-35, X-39):

| Made in | What | First event needed? |
|---|---|---|
| R5 | Opt-out, suppression | `contact.opted_out` exists only in version 1, so nothing ever waits for it, and it wakes nobody (S08 §6.4). *Its second half,* the settlement, is still missing: the monitor has it made in R11 (S07 D6), also for a suspended tenant |
| R5 | Hold, end of a permission, stop, end of a role | No event with versions. Second half as above |
| R5 | Requests, orders, closures of meetings | No event |
| R6 | A thread that is made anew for its mark | A thread has no events |
| R7 | Withdrawals of approvals; `requires_human` for actions; `needs_person` for meetings; goals | Nothing new comes into being; state without event and version, as above |
| R8 | `calendar_reads`, `calendar_facts`, `recovered_touches`, **`restore_unknown_meetings`** | No event, no version |
| **Never** | **Inbox items and their messages** | **`inbound.received` would be missing,** and the answer of a person has version 2. They come in R11, by the ingress |
| **Never** | **Receipts and delivery reports** | They move an action, with an event. They come in R11 with the fetched messages, or by S07's look-up. If the send itself is gone, there is nothing to hang them on; a bounce or a complaint suppresses the address all the same |
| **Never** | **Goals, actions, meetings that came into being after T** | Lost; R8 shows such a meeting to a person |

**Who may erase again, and when** (E23; `REVIEW_S10.md` X-20 and the conditions of the security reviewer, S09 §4.2 and §9.2). It counts for **every** erasing function, not only for one person.

| Cause of the order | Login, by `session_user` | When | What the function leaves out |
|---|---|---|---|
| `restored` | **Migration login,** through the restore command | Only while step R5 or R6 is open **and** the newest row in `database_epochs` does not fit the cluster | "Settled", "no send open" **and, for a whole goal, "no model call open"** (X-28). **Not** that the opt-out is stored, **not** the approval |
| `restored`, left over | Clean-up login | Only when the restore is over (below) | **Nothing.** Every normal check, the approval among them |
| Any other cause | Clean-up login | As in S09 | Nothing |
| Everything else | | | Refused |

- **Why the shortcut is safe in R6:** no program runs before R10, and no program login can make the epoch row fit or write a step. "While the restore runs" would be too long, because programs start in R11.
- **`restore_steps`** (*no tenant*): `restore_id`, `step`, `entry` (`opened`, `agreed`, `closed`, `abandoned`), name, reason, hash of a list, number of a platform stop, time of the database; **in the first row of each restore, and only there, `t` and `t_oldest`, with `t_oldest` ≤ `t`** (CHECK; X-58). One more `entry`, only in R11: `way_in_open` (X-59). **Insert only, only by the restore command with the migration login; no program login has any right on it,** not even to read. A step is open from its row `opened` to its row `closed`. The next one is opened in the transaction that closes the one before; R11 is the last. R0 to R4 stand in the record outside, and are entered here after the migrations of R4, because an old copy may not have the table. **A new restore first marks every step that an earlier one left open as `abandoned`:** a copy that was taken in the middle of a restore brings such a step along. **What that earlier restore had not finished asking is asked again from its own T on (§6.3, X-58).**
- **Orders with the cause `restored`** are written only by the migration login, only while R5 is open, with their items. A trigger looks at `session_user` and at the step. **Nobody can change the cause of an order.** The clean-up login can write none at all.
- **The approval.** The cause alone never counts as one. What counts is the row `agreed` of R6: a name, and the hash of exactly this list. The function computes this hash itself from the stored orders of this restore **and their items, the meetings to be closed among them (X-26),** only from columns that never change. An order **or a meeting** that came later, or that is missing, gives another hash, and everything is refused. *Afterwards,* for an order that is left over, this row counts as its approval, or a new decision of the security role in the normal way.
- **The restore is over** if all three are true: the newest epoch row fits the cluster; the newest row there of the kind `restored` names a platform stop; that stop has its release (R12). No row, or a look that fails, means "not over". The release of tenant stops asks the same (§6.1).
- **A whole goal that had been erased before the restore was already over. Its text must not come back only because the copy is older** (decided by the orchestrator). `purge_goal` still asks that the goal is over. So R6 does two things for it, in this order, each a transaction of its own:
  1. **End the goal,** if it is not over at T: from its state to `cancelled`, by the one module that changes goals (`goal_writes.py`), if state and version are still as read. In the same transaction one row in `restored_goals` of the kind `ended`, and one row in `governance_log`.
  2. **Then `purge_goal`,** as always.
  - **No event and no new version,** by the rule above. *Price:* the page of events of this goal shows no end. The screen reads `restored_goals` and says **"Ended: erased before the restore".**
  - **Only for a goal whose order stands in the agreed list, has the scope `goal`, and was carried out before the restore.** The list outside the database says so for each order. An order that was approved but not carried out ends no goal; it is left over. **The database holds the command to this with a trigger (§6.6).**
  - R6 shows each goal that it will end, by ID and with its state at T, and the person agrees to exactly this list.
  - *No program runs, so nobody competes.* Its open actions go the way of R7, like all others.
  - **A model call that was open at T counts as ended,** because no program runs that could bring an answer (X-28). The row of the call stays, only its text goes. Its money is settled after R11: the monitor starts a workflow also for an ended goal with an unsettled call (C, `monitor.py`; U with an emptied goal).
  - *What is lost:* if the goal had been completed in the gap, it now stands as `cancelled`. `restored_goals` says why.
  - **This is an exception to OD-5 of S03, "the system never cancels a goal". It is not settled:** it is open for the owner's objection at the gate (E24).
- **What an order `restored` erases is searched anew in the copy** (confirmed by the orchestrator and the design reviewer). The list outside names only the scope: the goal, or the person in the goal and the part. *Why:* the older copy can have rows that were gone when the order was made, or lack some that it named. `purge_goal` and `purge_contact_in_goal` refuse both, and R6 would stand still. **For a meeting the item names the meeting itself, and with it all its facts, attendees and calendar bodies, also those that come later** (X-41; S09 §4.2); otherwise the fact that R8 stores would make the order incomplete for ever. R5 makes the items with the same search as S09, **as its last act, after every other entry is in** (X-27), and they stand in the hash to which the person agrees.
- **The order in R6** (X-27): whole goals first, then one person in one goal, then the contacts, then the names. The contacts ask for the marks in all goals; in another order `purge_contacts` answers `order_incomplete`, and R6 stands still.
- **A meeting whose order was already carried out waits for nothing** (confirmed by the orchestrator and the design reviewer; X-26). At T it may still be `booked` without a check, and the function would wait for it again. So R6 first closes it as "not counted" (`meeting_closures`, reason `erasure`). **This holds for a part `meeting` and for a whole goal that is erased again.** A meeting that is counted at T holds up nothing and stays as it is.
  - **This is the second kind of closure; the first comes from the list in R5** (table below). **The person agrees to these closures too.** R5 stores each one as an item of its order with the mark "to be closed" (*found while writing:* the hash can only cover what is stored before the agreement; the mark is a new column of 0012). R6 shows each with its goal, start and state, and closes no other.
  - *A count can be lost.* If the meeting was checked and counted in the gap, the outside list does not know it, and after R6 it can never be counted. That can be a number that a customer pays for, or one that ends a goal. R6 says this beside each meeting.
- **Two kinds of closure** (X-38):

| | R5, from the list | R6, new |
|---|---|---|
| Names | The person from the list **and** the restore. *If this person came into being after T, the database does not know them;* then only the restore, and the ID stays in the list outside (*found while writing*) | Only the restore. Nobody is signed in; name and hash of the agreement stand in `restore_steps` |
| Only if | R5 is open, and the row is noted under its entry of the list in the same transaction | R6 is open, the meeting is marked in the agreed list, and its order was carried out |
| Reason | As in the list, `erasure` or `doubtful` | Only `erasure` |

  A CHECK refuses a row with neither person nor restore; a row without a restore needs its person, as today. The approver login writes the same table, so the trigger has the form of §6.6: `session_user` first, the look at the restore in a statement of its own. The rule that a meeting is counted or closed, never both, stays for these rows too.
- **What can be left over:** the part `meeting` of a person whose meeting is still waited for, and an order that had been approved but not carried out. Each is named in R6 and again in R11, before the owner decides. **Such a whole goal comes back `paused`, with its text, and nobody else would end it;** so R11 says what to do (§6.1).
- **What only the daily clean-up would take is shown in R6 and not erased there.** It gets no cause `restored`. The clean-up command takes it after the restore, with a normal order.
- *An action that was `dispatching` at T* loses its text in R6, also in a goal that R6 has ended, and keeps ID and `operation_key`, so that R8 can still assign the send.

| In the gap | Table | What the trigger would normally ask | After the restore |
|---|---|---|---|
| Somebody opted out; end of a permission | `suppression_entries`, `contact_permission_ends` | Login approver, ingress or import | There again, before any program starts |
| Hold | `destination_holds` | The inbox item | Held again. **If the reply itself is gone, nobody can answer it:** the screen says "The reply was lost in the restore", and the only button is "Treat as opt-out" (J-06). **This button has a way of its own; see below (X-39)** |
| A stop was pressed | `stop_events`, `platform_stop_events` | Login approver or operator | Pressed again with the reason `restored`; for a tenant `source_ref` = epoch and number of the first entry |
| A stop was **released** | – | – | Not repeated. The old stop is still there; a person releases it anew |
| A tenant was suspended | `tenants` | Exclusive gate | Suspended again: only the `UPDATE`, under the gate; its stop is an entry of its own. The trigger's new row in `tenant_status_changes` is noted under the first entry. **The *lifting* is not repeated:** a tenant that was suspended and set free again in the gap is suspended after the restore, and a person lifts it anew. That is the safe side |
| A role or a person was ended | `user_role_ends`, `user_ends` | A supervisor's step-up (I1) | Ended again without one. **The end of the last supervisor is refused by I2;** then the entry goes to a person (§6.5), **and this person's sign-in is held until then (F10-4, below)** |
| A connection, webhook key or connector was closed | S08, S09 | Operator | Closed again |
| A role was **given** | – | – | Lost. A supervisor gives it anew |
| A person asked for deletion | `privacy_requests`, `erasure_orders` with the cause `restored` | A decision of the security role (I3) | The request is there again. If the order had run: erased again, in R6, after a person has agreed to the list, whatever decision was there before |
| **One person was erased in one goal** (S09 v0.10) | `erasure_orders`, scope `contact_in_goal`, cause `restored`; the marks on `contact_threads` | An approved decision, the opt-out stored and settled, no send open. **In R6: the opt-out stored, the agreement of R6** | Erased again in R6, for this contact alone; the parts that were done get their mark, **also where the thread itself is gone: then it is made anew.** The other contacts of the goal are not touched. If goal or contact did not exist yet at T, only the hash stays suppressed |
| **A whole goal was erased** | `goals`, `restored_goals`, `governance_log`; `erasure_orders`, scope `goal`, cause `restored` | A person's command; a goal that is over; a decision or a rule in force | Ended in R6 if it is not over at T, then erased again. It never comes back `paused`. If it did not exist yet at T: nothing |
| **Its wait for a meeting** | The order, with the stored start; `meeting_closures` | A person; an approved order | Waits again, **with the same start as before,** so a restore does not make it longer. **The order stays valid after the restore:** when the wait ends, the clean-up command carries out the part `meeting`, with every normal check. A closure is there again: the meeting is not counted |
| A contact was erased, perhaps also imported, in the gap | `suppression_entries`, reason `erased` | – | The hash is known again, and the import refuses it |
| A period for keeping data was made shorter | – | – | Not repeated by itself; the security role sees it on its list and enters it anew |
| An audit export was made | `record_chain`, kind `lost` | The sealer | It holds rows that are gone now. The chain goes on **behind the last number of the outside list,** with an entry "restored, numbers … to … lost". So a number never stands for two different records, and the check of an old export stays true |

This table belongs to the owner's review of the rights (Q-332).

**An end that I2 refuses holds the sign-in** (F10-4). Otherwise somebody who was ended in the gap, perhaps for a cause, could sign in again from R11 on.

- R5 writes a row in the new table `sign_in_holds`: tenant, person, epoch and number of the entry, later the end with name, reason and time. While it is open, no session and no step-up is made for this person; a trigger holds that, not only the program (S09 §4.1, §5.2). **It asks by tenant and person of the new row, through a function with the owner's rights that sets the tenant itself** (F10-13, §20.3). If it asked with the setting of the caller, an empty or a wrong one would show no hold, and "none seen" would let the person in. **Only the trigger may call this function** (D1): EXECUTE is taken from PUBLIC, and no login has it, not the identity login either. **And the look at each request asks for an open hold too** (X-76; S09 §5.4): in a late act (§6.3) a sign-in at the same moment sees no hold yet, and the act does not see the new session (tried by the reviewer: 40 of 40).
- **The screen says why:** "Your access was ended before the database was restored. An operator has to decide." It says so only after the provider has confirmed who the person is.
- **The company cannot be locked out for good.** An operator command ends the hold at any time, with name and reason, and leaves its row in `governance_log`; **from B9 on a second person agrees, as Q-317 proposes for entering a supervisor.** It needs no supervisor, no step-up and nobody of the company. Then this person signs in, enters a second supervisor, and that one ends the first in the normal way.
- *What is not decided here:* whether a held supervisor counts as "none", so that the operator may enter another one at once. That is a form of replacing, so it belongs to **Q-317, the owner's.** Until then the only choices are to hold or to end the hold.
- A second restore from an older copy makes the hold anew from the same entry. That is the safe side.

**A hold whose reply is gone** (X-39). The normal answer of S08 is a row in `reply_reviews` and the event `conversation.reply_reviewed`, version 2 of the inbox item. The item is not there, so the row would be refused or the event put aside.

- **"Treat as opt-out" stores only the opt-out,** in the name of the signed-in person, as every opt-out: `suppress_destination`, commit, then the second half. No review, no `reply_reviewed`. The hold stays; it does no harm.
- **It cannot be lifted without the reply.** With a reply S08 allows it: a person reads it, the worker has finished the item, and the answer is "no". Here nobody can read anything, so there is no such button.
- **If R11 fetches the reply again,** the item comes in with its first event, and the question is asked in the normal way. The ingress makes a hold of its own for it. The answer "no" then also ends the restored hold, **but only if provider and event ID in the list are those of the fetched item; 0012 gives `destination_holds` two columns for them, set only by the restore (X-44)** (*found while writing:* without this the address would stay held for ever, although a person has answered). Another ID: the restored hold stays.
- *A hold on a domain* has no address that could be suppressed, so it has no button. It stays until its reply is fetched again. R11 names each one to the owner: nobody at this company is written to.

### 6.3 Nothing is sent twice (Q-333)

**The danger:** a mail that was approved at T and went out one minute later is, after the restore, approved and *not* sent. The database would allow it: its row in `action_dispatches` is gone. **And whatever stood still at T may have moved on in the gap** (J-07):

| State at T | What may have happened in the gap | After the restore |
|---|---|---|
| **Action `proposed`, `awaiting_approval` or `authorized`** | Approved and sent | `requires_human`, reason `restored`; never `blocked`, which would claim that nothing was sent. An approval that was given is void. The address counts as "perhaps written to" |
| Send begun or `unknown` | Settled | The normal way of S07: ask, never send again |
| **Action that had ended:** expired, `policy_changed`, `not_sent` … | Somebody pressed "again", and the new mail went out | Stays ended. **No "again" for any action that is older than the newest epoch of the kind `restored`.** A planned move (`moved`) loses no time and ends nothing |
| Created and sent after T | – | We know nothing about it. The start of the send stands in the list, if it is not in the tail; the provider's list has the rest. Each hit writes a row "perhaps written to" |
| Reply read, offer or invitation sent (S8) | Answered already | The reply may be fetched again, but `recovered_touches` refuses **every purpose, also the exceptions of S08** (S8 §3 K) |
| Meeting `requested` | Booked | `needs_person`; it keeps its slot. **Its version stays, and there is no event** (X-30). **If the booking had started at T** (its row in `action_dispatches` is there), S07 asks the provider in R11 as always; the receipt makes `booked` or `failed` of it, with its event. **If it started in the gap, the start is gone, and without it the database takes no receipt** (S07 §4.1; *found while writing*). Then it stays `needs_person` and can never be counted. R8 finds it with `list_booked` and shows it to a person; the customer has it in the calendar. A person can close it |
| Meeting `booked` or counted | Cancelled, moved, counted, reversed | **R8 reads every open or counted meeting anew and stores only the facts** (`calendar_facts`). The new check, the change or the reversal is made by the meeting worker in R11, with its normal events; the restore command could not write them. **If the calendar does not know the meeting, there is no fact, and it stays as it is until its check** (`failed` comes only from a receipt). The shown count is right only after that. See "open fact" below |
| Meeting made and booked after T | – | S08 would call it `not_ours`. R8 shows it to a person: the customer has it in the calendar |
| **Goal not ended** | Paused, cancelled, completed | **Comes back `paused`; a person resumes each one** (J-06). Except a goal that had been erased as a whole: R6 has ended it (§6.2). `restored_goals` says why in both cases. See below |
| Hold open | A person had answered it | Stays, is asked again. Safe |
| Limits per day and goal for sends | Used up | `recovered_touches` counts towards them |
| Permission given, contact imported | – | Lost. Safe side |

- **A copy from the middle of an earlier restore** (X-58). The copy can be one that was taken while an earlier restore was still running (N10-95 (h)). *Example:* the first one went back to T1 and stood in R11, with some messages fetched and some not. Then a second one goes back to T2, in the middle of that. If it asked only from T2 on, nobody would ever ask again for a message from between T1 and T2. **It can be an opt-out, and nobody would know that it is missing,** because the list from T2 on is complete. The same holds for what was sent and booked, if the copy is from before the end of the first R8. So:
  - **The oldest T** is the earliest of: the T of this restore, and the T of each earlier restore that counts. **An earlier restore counts if it had begun before T and had not reached R12 at T** (X-63), that is, whose platform stop had no release then or which had not pressed one. *Only restores after the last one that had reached R12 before T count:* that one had asked for everything before it. Otherwise every later restore would go back for ever.
    - **It is asked for the moment T, not for today.** The rows in the database are as old as the copy, so they say it by themselves. The record outside is not: it may say "ended", because the first restore went on after T and ended well. **It has a time for each step, and these times are compared with T.** Otherwise the messages between the two T would be lost without a word.
    - *Two clocks* (mine; confirmed by the coordinator): the record outside does not have the time of the database. If R12 ended less than 5 minutes before T, the restore counts as not ended; if it began less than 5 minutes after T, it counts as begun before. Asking for too much does no harm. **The 5 minutes only hold if the clocks are close, and today's difference says nothing about then. So each step of a restore writes both times into the record outside. An earlier restore without the second time, or with more than 60 seconds between the two, counts as not ended** (security reviewer).
  - **It rules every question to a provider** (`list_sent`, `list_booked`, what came in), each from one hour before it, **and the lower bound for fetched messages.** Asking for too much does no harm: a message that is there is a repeat, a send that is known is assigned.
  - **It stands in two places, and the older one counts** (*the second is mine*): in the database, in the first row of each restore in `restore_steps`, from R4 on; and in the record outside, from R1 on. A copy from between R2 and R4 of the first restore has no such row yet; only the record tells it. A trigger refuses a first row whose `t_oldest` is later than the rows of the database say.
    - *Honest limit* (security reviewer): **the database cannot refuse one that is too early.** That one comes from the record outside alone, and it makes older messages count as "in time". So R11 shows the oldest T and where it comes from.
  - **Until everything from the oldest T on has been fetched, the tenant is closed for sends** (order of the coordinator): R8 writes the row `replies_unknown` for every tenant before anything is fetched. R11 ends it as `fetched` (below), by the operator command with name and reason, when the last request got a complete list from the oldest T on. *In this case the row alone does not let R11 close:* either the list is complete, or the provider has said "cannot". If the provider cannot go back so far, the rows `replies_unknown` and `sends_unknown` stay, and each ends by its own rule (below). *Confirmed by the coordinator, open to the owner's objection.*
  - *Limit:* if the record outside is lost **and** the copy is from before R4 of the first restore, nothing shows it.
- **New table `recovered_touches`** (tenant, `covers` = `address` or `tenant`, hash of the address, **`goal_id`, may be empty,** kind, time, source `journal`, `provider`, `void_approval` or `tail`, **`restore_id`** (until v0.9 "epoch"; the row of the epoch comes only in R10, and a late list belongs to the same restore)**,** `cause`, and `ended_at` with name and reason, **`ended_as`, and for a tenant the gap of its own (below),** written only by the migration login). S07's rule D1.9 (nobody is written to twice within 30 days) reads it too, for every purpose. The time is the latest possible one: for a void approval and for the tail the end of the old database.
- **It counts for the limits:** per tenant and day always, per goal where the goal is known. Code does this (S7 §6, rule 14), not D1.
- **The tail is always a hole** (J-05), also when the chain of files is whole. A list that just ends looks complete and never is. For sends and bookings it is closed only by the provider's *complete* list (`list_sent`, `list_booked`) from one hour before the oldest T until the end of the old database. If the provider cannot give it, nobody knows whom we wrote to: then the tenant gets a row with `covers = 'tenant'` and the cause `sends_unknown`, and every address of it is refused **for 30 days,** or until a person ends the row. **The 30 days belong to this cause alone** (below).
  - **It is a wait with a name of its own, `closed_for_sends`,** not S07's `contacted_recently` (P-11): that one ends the action, so people would write and approve for nothing, for 30 days or longer. An approval still expires as always. The screen says "Closed for sends until …", **or, where no time ends it, "Closed for sends until the owner decides",** already at the draft and at the approval. Model calls and tools go on.
  - **Ending it is an act of its own, possible also when the restore is long over** (P-04), for example when the provider's list comes on day 5. An operator command, with name and reason. The database permits it to the migration login without an open step **(only an end as `fetched` needs its step, below)**, once, only from empty to set, and nothing else in the row changes.
  - **Only such a row can be ended:** `CHECK (ended_at IS NULL OR covers = 'tenant')`. A row for one address stands for a known or possible contact, and no list undoes that; it counts its 30 days, also after the tenant row was ended. Agreed with the author of S07.
  - **First the addresses, then the end** (my addition): the late list brings rows with the source `provider`. The migration login may add these at any time, because they only refuse. The command writes them and the end in one transaction.
  - One row for each `cause`: `sends_unknown`, `replies_unknown`, `list_lost`. Each ends for itself. A list of what was sent says nothing about opt-outs that came in.
  - **When such a row ends hangs on its cause** (decided by the coordinator, open to the owner's objection). **The line: where an opt-out may be missing, time heals nothing.** `sends_unknown` is about writing to somebody too often, and for that the 30 days were made.

    | `cause` | Ends | By time? |
    |---|---|---|
    | `sends_unknown` | After 30 days, or earlier by a person with name and reason | **Yes, only here** |
    | `replies_unknown`, also after a first restore | `fetched`: everything from the oldest T on is there. Or `owner_decision` | Never |
    | `list_lost` | `fetched`: the missing files were found and all their entries are in the database. Or `owner_decision` | Never |

    - **Each row of a tenant keeps its own gap, from the start** (X-69): `gap_from` and `gap_to`; for `list_lost` the epoch and the numbers of the first and last missing file. *Why:* a customer can still be closed from an earlier restore. If the row asked only for the oldest T of today, that old gap would count as looked at.
      - `gap_from` is the oldest T, set at the insert. **`gap_to` of `replies_unknown` is 300 seconds after the public way in was opened** (mine): until then a webhook could be refused (X-59). R8 cannot know that time. So a trigger fills it once, in the transaction that writes `way_in_open`, only for the migration login, in every row where it is still empty, also in one that a restore given up earlier left behind. **A row that is written after the opening (R11, when the fetching breaks off) gets the same moment at its insert** (X-73): the trigger looks for the `way_in_open` of this restore. Otherwise its gap would never have an end, and neither a late run nor the owner's decision could name it.
      - Afterwards nobody changes any of it. An empty `gap_to` means "the way in is not open yet".
      - **The 300 seconds here and the window for webhooks (S08 §6.1, step 6) are one named constant** in the contracts (security reviewer). Two numbers could drift apart, and then the gap would end before the last refused webhook.
      - *A connector that was started in the gap and is not in this copy* (F10-3): the row gets the mark `owner_only`, set at the insert and never changed. Nobody knows whether that provider was asked, so only the owner's decision ends it.
    - **`fetched`** is refused by a trigger unless all of this is true. *For `replies_unknown`:* R11 is open; no `owner_only`; and for **each** provider of this tenant for what comes in there is a finished, complete request that begins at `gap_from` less one hour or earlier and was recorded at `gap_to` or later. No provider at all: refused. *For `list_lost`:* R5 is open, and each missing number is known as `written`; if the last number is not known, refused.
    - **`owner_decision`** is one decision for one row: name, date, one of two reasons (`not_looked_at`, `looked_at_later`), and the ID or hash of the decision record. It names the gap, and the command compares it with the row. CHECK: a row with the cause `replies_unknown` or `list_lost` ends only with `ended_as`. A cause that the rule D1.9 does not know never ends by time either.
      - **It leaves a row in `governance_log`, in the same transaction** (security reviewer): the ID of the row that it ends, the ID of the decision, and a hash over row, `cause`, `ended_as`, gap and decision. A trigger refuses the end without this row. The check of the chain (S09 §9.3) compares the hash with the row, so a later change shows.
      - So a `list_lost` that is left after R5, and a `replies_unknown` that is left after R12, can be ended only in this way.
    - *Honest limit 1:* **the database cannot know that the name is really the owner's.** The command runs with the migration login, and whoever has that login can write any name.
    - *Honest limit 2:* that the list was complete is the word of the command. It sets `finished_at` and `complete` at the request, once; the ingress cannot.
    - **The price: such a customer stays closed for sends until the owner decides,** for months if nobody does. R11 says so (§6.1).
  - **What turns up after R12** (X-68, F10-2). The provider gives its list on day 5, or somebody finds the missing files. Then the opt-outs in them must count, **and nothing is destroyed, released, counted or sent by it.** Neither way ends a row; that stays the owner's decision, now with the reason `looked_at_later`.
    - *Messages:* the operator starts the fetching program once more, for one row with the cause `replies_unknown` and a filled gap, **open or ended** (X-72), and one provider. First the restore command records a request of the kind `late` for the gap of this row, and a row in `governance_log`; **a trigger refuses the request without this row from the same transaction** (F10-12), in the same form as for `owner_decision`. *Why also an ended row:* a customer whom the owner has opened early gets mails again, so there a missing opt-out does harm at once. It frees nothing: such a request can only refuse, and it ends no row. If somebody opts out in this way who was written to in the meantime, the screen of R11 names it for a person. **What refers to such a request can only be `set_aside`, held by a CHECK;** its opt-out and its hold count at once, a planned message is blocked, a person looks. The trigger refuses it unless the provider's time lies in the gap, from 300 seconds before `gap_from` on.
    - **What is newer than the gap, older than 300 seconds before `gap_from` (X-75), or has no readable time, is not stored.** It is searched, and an opt-out counts at once, with the source `fetched`, the late request and the event ID. *Why:* a stored copy would turn the good webhook of a new message into a repeat (X-49). A message without a time, **or an older one,** is named for a person, by its event ID, in the record outside.
    - *A found file of the outside list:* the restore command checks its signature with the key of its epoch. **The database cannot; that is the command's word.** **The rule (F10-9; [ORC], open to the owner's objection): what only refuses or protects is carried out at once. What destroys, releases, counts or sends is only named, and a person does it.**
      - *Carried out at once,* with the source `restored` and the first entry as in R5: opt-outs, suppressions, holds, ends of permissions, stops **(also of the whole platform)**, suspensions, withdrawn keys and connectors, ends of roles and of persons. `journal_entries` notes them, so that no fact gets a second entry. *Why:* a person whose role was ended in the gap, perhaps for a cause, would go on acting, and a key that was withdrawn after a leak would work again, until somebody did it by hand.
      - *Unless this database holds a later act on the same object:* the same role given again; **for a suspension only its lifting (`tenant_status_changes`), never the release of a stop** (X-85: a person of the customer may release a stop, but may never lift a suspension). **"Later" means: after the release in R12** (D2). Each entry of a found file is from before it, so no two clocks are compared. That act was a person's. Then the entry is named and not carried out. *Mine:* what somebody did in R11 does not count as later; then the entry is carried out, which only refuses.
      - **Every stop from a found file counts, without a look for a later act** (X-86; [ORC], the stricter form, open to the owner's objection), for a connector, a tenant or the whole platform. A release names the one stop that it ends (S07, G-02), and this stop was not in this database, so nobody has released it here. *The price:* one more release by a person; for the platform a pause for all customers until then. **The same entry never counts twice, also not after a person has released its stop:** the key over epoch and first entry (S07 §4.1) and the note in `journal_entries` see to that. *Found while writing:* `platform_stop_events` has no such column and key yet, so for the platform only the note holds; both come with 0012 (E3).
      - **A hold ([ORC]) is only named in two cases,** both found by provider and event ID (X-87). *(1)* The reply is here and has a hold of its own for the same address, open or ended: that one stands, or a person has ended it. This also closes the gap in which somebody answers "no" while the command is looking. *(2)* A person has answered the question `opt_out` of this reply, in R11 or after it; no other question counts. Nobody would be asked again, so the hold would stay for ever.
      - **A stop of the whole platform** keeps every customer back until a person releases it. The restore stays over, because that look asks only for the stop of R10 (§6.2).
      - **The programs are running now** (*mine*). So each act takes the way of the normal act: the same gates and locks in the same order, and its second half afterwards (S07 D6; S09 §6.1). In R5 nobody else was there. An end of a role or a person also ends the open sessions of this person, in the same transaction.
      - **An end that I2 refuses** gets its row in `sign_in_holds` (§6.2), and in the same transaction the open sessions of this person end; in R5 to R7 all sessions end anyway.
    - **Only named, in the record outside and on the screen of R11:** **orders for erasing,** because erasing cannot be undone and the database has gone on since R12; closures of meetings, because they decide what counts; shortened periods; the start of a connector, which is never made from an entry. A person does each in the normal way. Somebody whose data had been erased may be back in this database.
    - *Price:* a reply that comes in late never goes on by itself, and a receipt or a change in the calendar from the gap is not worked on. If the provider repeats a webhook from the gap afterwards, it is a repeat.
- **Opt-outs in the tail:** those by mail are fetched (next line). Those pressed on our own screen are gone, and no provider can help. R11 says so, and a person decides (Q-342).
- **Replies that came in during the gap** are gone too, and the provider will not send them again because we had said "received". Among them may be opt-outs. **The restore command does not store them** (X-35): `inbound.received` would be missing, and the answer of a person could never be delivered. So there are two steps:
  1. **R8 asks for each tenant only whether the provider can give a complete list of what came in,** from one hour before the oldest T. If not, the tenant gets the row `replies_unknown`: closed for sends until all of it has been fetched or the owner has decided, **never only for 30 days.** What the provider can give is fetched all the same.
  2. **In R11 the messages come in,** from one hour before the oldest T until now, with the login of the ingress and by the way of a webhook: S08 §6.2, one transaction for each, with suppression or hold and with its first event. That is the function of Q-287 (E5). Delivery reports and events of the calendar come the same way. A message that is there already is a repeat.
  - **So every opt-out in them counts before the first send:** it stands in the same transaction as the message, R11 closes only when a last request finds nothing new (below), and no send is possible before R12. If the fetching breaks off for good, the tenant gets `replies_unknown` now, and only then can R11 close.
  - *The window of 300 seconds does not count for them* (*found while writing*): these messages are old, and S08 would put each aside as `outside_window`, so no person would ever be asked. Instead of the signature stands our own question to the provider. **The security reviewer has said yes to this one point, with six conditions; the exception hangs on our own request, never on the message.** *"Its time" is always the provider's own time of the event, never the time of sending that a mail claims; that one comes from a stranger (S08 §6.1).* **Two moments must not be mixed up:** *the oldest T* belongs to the copy and gives the lower bound; *the request* is the moment when our question was recorded and gives the upper one. The order of the looks:
    1. *Is the event ID there already?* Then it is a repeat, whatever its bytes and its time (X-42). **This look reads only the unique event ID in `webhook_inbox`, never `source_ref` of a suppression** (security reviewer); otherwise the ID of a message that was not stored would count as seen after all. Its text is still searched and may suppress. **No connector is stopped,** because a list hardly gives the same bytes as a webhook. The same the other way round: if the stored message was fetched and a webhook comes later, the hash is not compared either. The UNIQUE on the event ID covers both ways in; the second arrival is no error.
    2. **Is it newer than our recorded request? Then it is not stored** (X-49). Its text is searched, and an opt-out counts at once: a transaction of its own stores only the suppression and its event. **Nothing else of the message is kept: no text, no row in `webhook_inbox`, and its event ID does not count as seen;** otherwise the webhook would be a repeat after all. **The entry says where it comes from** (below). Everything else, the hold too, comes with its webhook, because the public way in is open, or with the next request. *Why:* a stored copy would be `outside_window`, and the webhook that comes seconds later, with a good signature, would be "a repeat". A delivery report, a change in the calendar or a normal reply would be lost only because we had fetched.
    3. *Is its time between the oldest T minus 300 seconds and our recorded request?* Then it is worked on like a webhook that came in time.
    4. *Is it older, or has it no time that can be read?* Then it is stored and set aside (`outside_window`, `unreadable`): an opt-out in it counts, and a person looks. **It sets nothing off:** no receipt, no fact, no send; it can only suppress, hold and block (S08 §6.4). **By itself it ends no hold and changes no meeting, also if it is a delivery report or a change in the calendar. The "no" of a person is an act of its own and may end the hold in the normal way; the screen first shows how the item came, that it is set aside, and why. It never ends a suppression.** An unreadable one stops the connectors as always (S08 §7.5). If its webhook comes later, it is a repeat; nothing is lost silently, because the stop makes a person look at the event at the provider.
  - **The security reviewer has said yes** to three points of X-49 and to the CHECK of X-50, with conditions; all of them stand in this section:
    - *What is newer than the request is not stored.* This takes the place of their condition 3 only for the time after the request.
    - *The lower bound is T minus 300 seconds* (the oldest T, X-58). A normal webhook may be 300 seconds old; a message from the last seconds before T whose webhook came after T was good then. **It is safe only because the look at the event ID comes first:** a message from before T that is in the copy is a repeat.
    - *The row keeps the provider's time, and the database checks both bounds* (below).
  - **Where an opt-out from a message that is not stored comes from** (condition of the security reviewer: fetched, request, event ID). `source_ref` can hold both IDs without losing its meaning, so S07 gets no new column: `source` = `fetched`, a new word that only the login of the ingress may write, **held by the trigger of S07 on `session_user`, not only by the program. The restore command cannot write it either: an opt-out that comes back from the list has the source `restored`, a word of the migration login alone, and `source_ref` = epoch and number of its first entry; so a second run or a second restore stores nothing twice (agreed with the author of S07). The word comes with 0012 and not with 0009, which makes this login, because it is needed only after a restore;** `source_ref` = ID of the request, a full stop, event ID. An event ID never holds a full stop (S08 §6.1). 0012 brings a CHECK: with `fetched` both parts are there and have their form; with another source of the ingress `source_ref` is one plain ID. **So none of the three can be empty** (N10-118). The same message seen twice under one request is one entry. *Deliberately no look whether this request exists:* a look that fails would lose an opt-out. *Limit:* that the program names the right request and message is its own word. **So R11 lists, before it closes, each entry `fetched` whose request ID has no row in `provider_fetches`** (security reviewer). That is a report for a person, no refusal, and it needs no new right: the restore command reads both tables.
  - **When is it over?** (X-49) One request is not enough, because messages go on coming in. So it is repeated: the restore command records a request and commits it, the fetching program fetches the list and stores what is new. **It ends with a last request whose list is complete and holds nothing new that is older than this request.** What is newer does not count: it comes by webhook. **And this last request is recorded at least 300 seconds after the public way in was opened** (X-59). *Why:* a message from just before the opening, whose webhook was refused, can be missing in the list for a moment, or carry a time a few seconds after our request. It would be "newer, comes by webhook", and its webhook is gone. The command notes the opening as `way_in_open` in `restore_steps`; both times are the database's. *Honest limit:* with much traffic this can take several rounds. The screen shows their number; if it does not end, a person decides, and the way out is `replies_unknown`.
    - *A message without an event ID* (*found while writing*) would be new in each round. Its ID is then the hash of its bytes (64 signs, so it fits the form of S08 §6.1). **The same for an ID that does not have this form,** longer or with other signs (reviewer): otherwise the row would be refused, and R11 could never close. If its webhook comes later with a real ID, there are two items; that does no harm. If the provider gives other bytes each time, the rounds do not end, and it is the person's case above.
  - *Our request is recorded first.* The restore command writes and commits one row for each question in the new table `provider_fetches`: tenant, provider, range, **the oldest T,** request ID, database time (**both set by a trigger, never by the command;** the first from `restore_steps`). Only the migration login writes it, only while R11 is open; **one of the kind `late` only when the restore is over, for a row `replies_unknown` with a filled gap, open or ended, and with its row in `governance_log`.** `finished_at` and `complete` are set once, by the migration login, only while R11 is open; **a late request never gets them, so it can never end a row.** The login of the ingress can only refer to such a row.
  - *The database enforces it.* `webhook_inbox` says how a row came (`webhook` or `fetched`), and a fetched row that is worked on refers to a request of the same tenant and provider. A trigger accepts this reference only while R11 is open: the epoch row fits, and the platform stop of the newest restore has no release. It does not read `restore_steps`. **A fetched row without the reference, or with one of the kind `late`, can only be `set_aside`, with any reason; never `received`, `applied` or `ignored`** (CHECK, X-50, F10-2; the row carries the kind of its request, held by the foreign key). *The narrow form of v0.11, "only `outside_window`", would have refused an unreadable message, so R11 could never have closed, and the later erasing of a fetched message (`set_aside`, `erased`).* An answer of a person to such an item is stored as always, but the item stays `set_aside`. **So "is this still to be answered?" is asked by the row in `reply_reviews`, never by the state** (S08 §6.3). All these columns are set at the insert and never later. Without a reference the trigger ends before it asks anything, so a normal webhook never depends on it. A fetched row has no `key_id` and no `sent_at`; these belong to a signature.
    - **The fetched row keeps the provider's time, in a column of its own** (`provider_time`; empty for a webhook, and for a fetched message without a readable time). **Then the database checks the bounds, not only the program:** a row with the reference needs this time (CHECK), and the trigger refuses it unless the time lies between the oldest T minus 300 seconds and the time of the request. Both stand in the row of the request. **The column cannot be changed after the insert:** no login of a program has UPDATE on it, and a trigger refuses it to everybody.
    - *What this does not hold, both the program's own word:* the database cannot know that a message is newer than the request if the program stores it without the reference. Only the program, N10-110 (j) and N10-118 stand against that. And the time is what the program says it read; a taken-over ingress can write a wrong one, but only while R11 is open.
  - *Who fetches* (X-43): **a program of its own, only for R11 and for a late run (above), with the login of the ingress.** It shares the function that stores. It alone gets the provider's key for reading, only for the time of the run, and it opens no port. The public process has neither this key nor a parameter for it; it always checks signature and window, and nothing in a request can set the mark.
  - *The order* (mine): the public way in is opened first, then the request is recorded. The other way round there would be a hole between the two.
  - *Honest limit:* the answer of the provider is trusted because of the TLS connection with our key, not because of a signature on each message, as in every other call to the provider.
- **An open fact** (X-34) is a row in `calendar_facts` with the source `read` whose read has no row in `meeting_check_claims`. In normal work there is none, because fact and claim are stored in one transaction (S08 §8.3). So nothing must mark what the restore has read.
  - *Who finds it:* the monitor of S08, with one more row. It starts the workflow of this meeting, also in the emptied Temporal. **R11 asks the same question.**
  - *What the worker does:* it asks the calendar nothing. Its transaction begins with the claim for exactly this read; then check, change or reversal with the normal events, **or nothing, if the fact says what is known already.** The claim is there in each case, so the fact is no longer open.
  - *What does not count as open:* a fact of a goal or a person who has been erased meanwhile. Its transaction stores nothing, not even the claim.
  - **A suspended tenant** is named to the owner in R11 and holds up nobody; otherwise the platform stop would stay for all customers. **Its open facts are not lost:** the monitor asks only for active tenants, and as soon as this one is active again, the same look finds them. Releasing its stop alone is not enough while it is suspended. Until then its number of meetings is shown as "not checked since the restore".
- **A number that is too low must look like it.** Beside the count of meetings the customer sees from R11 on: "N meetings are left open because of the restore and are not counted." N is the sum of two numbers:
  1. *Meetings that we know:* those from before the newest epoch of the kind `restored` that are `needs_person` without a receipt, and those with an open fact; **in both cases only without a row in `meeting_closures`** (X-52). Asked anew each time, so it goes down when a person closes one or the worker finishes one. One that was already `needs_person` at T is in it too; that is accepted.
  2. *Meetings in the calendar that this database does not know,* because they came into being after T. R8 stores one plain number for each customer in the new table `restore_unknown_meetings` (tenant, `restore_id`, number, **`range_from`, the beginning of its time** (X-60), whether the list was complete), without names or times of a meeting. **It goes down only when a person has worked through the list from R8 for this customer:** the operator command then ends the row, once, with name, reason and time (E18).
  - **"Does not know" means: no action of this customer has the `operation_key` of the booking in the list** (X-52). A meeting that was `requested` at T and whose booking started in the gap has its action here. It is in the first number, and must not be in the second one too.
  - **Only the row of the newest restore counts** (X-52). So that nothing is lost by this, R8 asks for the list from the beginning of the oldest row that is still open, if that is earlier than one hour before the oldest T; the new row then holds the old period too (*mine*). **The beginning is read from the older row itself, never worked out from the time of its restore:** after a third restore that would be wrong. **And the older rows end in the same transaction in R8 in which the new one takes over their time** (X-60), with the reason `taken_over` and the ID of this restore. Otherwise the operator ends the newest, the old one stays open for ever, and the next restore counts meetings again that a person has already worked through.
  - If the list of R8 was not complete, the sentence says **"at least N"**. **For N = 0 it says: "The calendar's list was not complete. There may be meetings that are not counted."** It is gone when N is 0 and no row of an incomplete list is open.
  - *The right to read:* the app gets one function that returns for its own tenant only this number and whether it is "at least". It runs with the rights of the owner and takes no tenant as input. The app gets no right on the new table. In the owner's list (Q-332).
- **Goals.** From `accepted`, `planning` and `running` to `paused`. `awaiting_approval` too, with `running` as the state to go back to, because what it waited for is void, and a resume into `awaiting_approval` is not allowed (D-28, D-55). `blocked`, `paused_budget` and `paused` stay as they are; nobody but a person gets them on. **Only their way back changes:** where it says `awaiting_approval` it becomes `running`; otherwise such a goal could only be cancelled (P-10). The deadline goes on running (D-56). *Price: a goal that had been completed in the gap must be looked at by a person, too.*
- **R7 writes no event `goal.paused`** (P-10). The contract knows only `operator_request`, `safety_stop` and `review_needed`, and the system may not write this event at all (S3, OD-5). Instead there is one row per goal in **`restored_goals`**: tenant, goal, `restore_id`, **`kind` with its reason (CHECK: `ended` with `erased_before_restore`; `paused` and `way_back` with `restored`),** state and way back before and after, **the `row_version` of the goal,** time of the database. One row for each goal and restore; insert only, only by the migration login; app may read it. (*Found while writing:* it names the restore and not the epoch, because the row of the epoch comes only in R10.)
- **The version of the goal stays as it is, in R6 and in R7. This is new for both reviewers;** they had accepted a version that goes up by one. Decided by the orchestrator after a look at the code, confirmed by the design reviewer (`REVIEW_S10.md` §16). S02 already had the rule: "No code may change `row_version` without writing the event in the same transaction". **What would have broken (C):**

| Where | What it asks | What would have happened after R7 |
|---|---|---|
| `dispatcher.py:192–201` in `apps/workers` | An event with version n needs the event n−1 of this goal, with a receipt | A person resumes the goal; the event finds no predecessor and is put aside for good (`predecessor_missing`). Every later event waits behind it, and the monitor starts no workflow for the goal |
| `effect_guard.py` in `packages/persistence` | A goal with an event put aside is held | It follows from the line above: no model call and no tool for this goal, ever |
| `activities.py:108–114, 214` in `packages/orchestrator` | A change by the system names as its cause the event with the goal's present version, exactly one | None is there. The paused goal cannot end at its deadline; an error at each try |

  So also red: NEG-42 of S02 and the check in `tests/security/_s03.py` (versions 1 to `row_version`, one event each). With the version left alone, a resume writes n+1 and finds n, and the deadline finds its cause. **The check "versions without a gap" must hold without any exception;** it is the cheapest test for this fault. The check "state = last event" (`test_s02_relay_delivery.py`) needs one exception: goals with a row in `restored_goals`.
- **A function of its own in `goal_writes.py`** (X-32), because `change_status` always adds one, and because the check for the one writer refuses `UPDATE goals` anywhere else. It asks for state and version as read. *For an end* it empties the way back; *for a pause* it sets it; for both it sets `status_entered_at`. *If only the way back changes* (`awaiting_approval` to `running`, for a goal that is `paused` or `blocked`), it changes nothing else. Only the restore command may call it; a check in the build looks for that. **It is safe only because no program runs:** the API takes a changed state with the same version as a defect (C, `store.py`).
- **What is given up with it:**
  - *A command from before the restore can fit by its version* (X-31). The higher number protected little: goals that were already `paused` at T kept their number before too, and a number from the gap can meet the same number later. **Two things protect. R7 ends all sessions and step-ups,** so an old request gets 401 and changes nothing. **And every command that changes a goal checks the state as well as the version.** Pause, resume and cancel do so today (C, `commands.py`); commands of later stages must (E25). N10-103 has the result for each.
  - *The last event no longer names the present state.* It says `running`, and the goal is `paused`. **Whatever shows the state of a goal reads `goals.status`, and for the reason `restored_goals`, never the last event** (E25). The API, the workflow and the monitor read `goals` today (C).
- **What the screen says** (X-33): "Paused by a restore", or "Ended: erased before the restore". **The row in `restored_goals` wins over the reason of the old event;** otherwise "plan accepted" would stand beside "paused". **The kind `way_back` is not shown** (X-36): R7 paused nothing there, the goal was `paused` or `blocked` before. **A row counts only while the goal still has the version in it;** if two restores left rows with the same version, the newest that is shown counts. So a goal that was resumed and later paused by a person is not shown as "Paused by a restore" again. A window that was open before the restore may know a higher version and would drop every answer about the goal; it is emptied when its session ends.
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

- Approvals and roles of the gap must be given again, and every open goal must be resumed. People who were waiting for a message do not get it for 30 days, and a whole customer can be closed for sends that long. **If opt-outs may be missing, that customer stays closed until the owner decides, without an end by time.** The owner decides whether they accept this (Q-333).
- If the only supervisor got the role in the gap, the tenant has none: that is the operator command of S09 (Q-317).
- **An old database can come back.** R0 closes its logins; if it could not be reached, it is destroyed as soon as it answers. Until then both worlds exist, and only the withdrawn keys keep the old one from sending.

### 6.6 Who may change a goal during a restore, and what holds them back

**Two changes are allowed to the restore command, each in exactly one step.** Both only with the migration login, by `session_user`, and only while the newest row in `database_epochs` does not fit the cluster (or there is none, §5.1).

| | **R6 ends** | **R7 pauses** |
|---|---|---|
| Open step | R6, and only R6 | R7, and only R7. *R6 is closed by then,* so "R5 or R6" of §6.2 cannot be meant for this change |
| Which goal | On the agreed list, scope `goal`, carried out before the restore. The database computes the hash itself, as in §6.2 | Any open goal |
| From | One of the seven open states | (a) `accepted`, `planning`, `running`, `awaiting_approval`. (b) `paused` or `blocked`, and only if the way back is `awaiting_approval` |
| To | `cancelled`, no way back | (a) `paused`; the way back is the state before, for `awaiting_approval` it is `running`. (b) The state stays; only the way back becomes `running` |
| Version | Stays | Stays |
| Row in `restored_goals` | `ended`, `erased_before_restore` | (a) `paused`, `restored`. (b) `way_back`, `restored` |

**How it is held (U):**

- **The row comes first, then the change,** in one transaction. A trigger on `goals` lets the migration login change a state only if the row for this goal and this restore is there and says exactly this: kind, before, after, version. At the commit a second, deferred trigger on `restored_goals` asks whether the goal really stands as the row says. **If it finds no goal, it refuses** (X-37): under FORCE row security that also happens when the tenant is no longer set. So there is no change without a row and no row without a change.
- **The rule for the row is the rule of the change** (table above). A trigger on `restored_goals` asks for login, step, epoch row and, for `ended`, the agreed list.
- **The trigger on `goals` fires only for the columns of the state:** `status`, `row_version`, `interrupted_status`, `status_entered_at`. The erasing functions run with the rights of the owner and empty the *text* of a goal; that must go on working, for the clean-up login too.
- **It compares `session_user` with the migration login first. For everybody else it ends there and lets the change pass.** Only then does it ask for step, epoch and row, in a helper function that only the migration login may call. *Why:* it also fires for every ordinary pause of the app, and no program login may read `restore_steps`. If the look stood first, nobody could pause a goal any more. **The comparison is a statement of its own, or a `WHEN` on the trigger; never `session_user = … AND helper()` in one condition** (X-37). PostgreSQL checks the right to a function when it makes the expression ready, not when it reaches this part, so the app would fail at every pause (from the reviewer's knowledge, not tried). **If the look fails, the change of the migration login is refused, never that of the app.**
- *What it costs:* helpers of tests, demo scripts and later migrations that change the state of a goal with the migration login are refused outside a restore. They must be adapted (G3).

**What this does not hold back, said openly.** The migration login *owns* `goals`. An owner has the right to UPDATE without having been given it. Taking it away would stop the erasing functions, which run with it, and the owner could give it back. **So the trigger holds back a mistake of the restore command. It does not hold back a person who has this login.** Such a person can:

- switch the trigger off, or replace its function;
- end FORCE row security. Even while it is on, it only asks for a tenant, and this login can name one itself;
- insert or delete a goal, for which the trigger does not fire.

What stands against it:

- No program that runs has this login. The restore command has it, in the hand of a person; from B9 on a second person agrees.
- **The catalogue is compared twice: after R4, and again right before R10.** For each trigger of the restore it looks whether it is there and switched on (`tgenabled`), at the hash of its function, and at owner and rights of the function; and at FORCE row security for each table. A difference stops the restore, and it is built again from R1, because nobody knows what was changed meanwhile.
- **What is switched off and on again between the two comparisons is not seen by them. The log shows it afterwards** (F10-5): the database's own log of what the migration login changes in the structure (triggers, functions, row security, rights) goes to a place that this login cannot reach. It is read right before R10 and around R12. A statement that no migration made stops the restore. *S10a:* the log of this login lies beside the record of the restore, so it is only rehearsed. *Limits:* what such a log holds at a managed database is **unchecked**; it shows afterwards and prevents nothing. **R4 sets new passwords in the same time, so they are sent only as their computed value, never as text; otherwise the log would hold them** (mine). **The form of this value** (F10-10): SCRAM-SHA-256 only, computed by the client, never MD5, whose value is as good as the password. The server accepts no `md5` and no `password` for these logins. Each password is random, at least 32 bytes, and goes first into the store of secrets; never into the record of the restore, a command line or an environment variable that a list of processes shows. *Such a value opens nothing, but it can be guessed against, and whoever holds it can pose as our server to a program that does not check.* So every connection of a program checks the server (`verify-full`; in S10a against a local certificate), and the place of the log is guarded like a place with secrets. A login of its own only for the restore, which owns nothing, would be a real barrier; that would be larger, and it is not proposed now.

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

Digests of the images; the commit; the number of the schema and how far back it fits; the hash of the settings without secrets; the policy files; the list of parts; the results of the scans; the list of what is new in the schema (§7.2); where the list of the journal keys stands (§5.2); who approved. `deploy`, `rollback` and `restore` take **only** such a file, never a loose version name.

## 8. Images, parts, Terraform

### 8.1 Images

- One build file; one image per program from the same base, so that no program carries the entry of another. **And no image holds a package that its program may not load (§11.5).** For that the packages that `apps/workers` needs must be split by program; today they are one list (C). Base image by digest, packages from `uv.lock`, no build tools in the result, own user without rights, file system read-only, no shell if a program does without.
- The image knows no secret, no `.env`, no test key, no fake provider, no migration of a drill. A scan of the finished image proves it.
- **Same source, same digest?** A second build on another machine is compared. If it differs, the record says where; it is no gate.

### 8.2 List of parts, scans, signature

- One list per image with system packages, Python, browser packages **and the Rust packages inside `temporalio`** from the lock file of its source package (S03-SEC-66). A test takes one known package of each kind and expects it in the list.
- Scan against known faults: a serious fault stops the release; an exception needs a name, a reason and an end date, and only the security reviewer enters it.
- **Signature: part (b).** It needs a registry and an identity of the build (B8). Locally only the digests are compared. The pinned versions of the CI actions were never checked against their source (R); that is done before CI may deploy anything.

### 8.3 Terraform (Q-339)

What can be proven without an account: form, types, our own rules on a plan with **invented answers** instead of the cloud (search: Terraform and OpenTofu both have such stand-ins). The tool and its AWS part must be downloaded; both are pinned by hash.

**What this does not prove:** that the cloud accepts it, that names, limits and versions exist, that a right really works, that a network is really closed, what it costs. So the result is called "checked without an account", never "works".

Our rules, each with a planted offence: database not public, encrypted, protected against deletion; storage private, versioned, encrypted; no network open to all but the entrance; **no way out to everywhere, for any program, and a list of its own for each one (§11.5);** no right with `*`; no secret in a variable, an output or the state file; logs with an end date; everything with the label `synthetic-only`; no peering to another account; the deploy identity only from the protected branch and the environment `staging`, never from a foreign copy of the repository; backups in the second account, which the first cannot delete.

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

**Each new login needs its own row in the policy of the event tables** (V-02; S07, S08 §5.2): which pairs of event and kind of thing it writes. Without a row it writes none. The relay's login stays without INSERT. A migration that writes events needs a policy for itself, because `ELSE false` binds the owner of the tables too.

Both change rights, so both need the owner's review before the merge. **After the split a take-over of the relay no longer reads all tenants;** one of the dispatcher still does, tenant by tenant.

**One relay for now** (SR-160). A transient database error counts against an event only if this relay has delivered another event since the last try. That count is in the memory of one process.
- *What two relays do:* an event can be tried without being counted while the other relay delivers. No healthy event is put aside by that, but a slow one can stay hidden behind the alert.
- **The check before a deployment refuses a second relay until the count comes from the database.** The program itself does not refuse: after a crash an old session can live on for a while, and tests run several relays on purpose. *Decided by the orchestrator, open to the owner's objection.*
- *Before more than one relay runs as normal,* the count comes from the database. The relay cannot see delivered events today: its row policy shows only rows with `published_at IS NULL OR published_at = now()` (C). So this needs a migration and a right. **Proposal, not tried:** each relay adds to a row of its own in a small table, in the transaction of its acknowledgement, and only if that changed the event. The count is the sum of all rows. The event keeps the sum of its last try. A sum that falls does not count, which is the safe side. **The right is the owner's decision with the pull request that brings it.**
- *When relay and dispatcher are split,* the dispatcher must also tell the relay whether an error was transient. Without that answer the error does not count, and the alert calls.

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
| Key of the journal program (§5.2) | New one in a new epoch or after a leak, entered in the list of keys and agreed by the owner (§5.2); the old public one stays as long as its files, **and checks only the files of its own epoch** | Sends, for as long as no file can be written |
| Keys of the cloud | None stored: short-lived identities | – |

**Two causes, two commands:** by calendar, with overlap; after a leak, at once and without overlap, then look at what the old one did. After every change each program must pass its start check again. **And after a restore everything is changed (R4).**

**Emergency access to the database** (RR-14, A-13, RR-11): nobody has a standing login. A person asks, a second one agrees, a login exists for one hour, reads only, everything is recorded outside the database. Writing needs a second request. **Without the second person of B9 this is only a rule on paper.** Locally the owner has the superuser anyway; S10a tests the procedure with an invented second person and says so.

### 11.5 No route out for the code that reads sources [P]

**The condition of the security reviewer:** before the first real source or connector, at the latest in S10, the code of `packages/integrations` and `packages/evidence` (S05) has no route out of its own. A rule inside the process cannot do it, because the same process needs the network for Temporal and the database.

**The form: a list of allowed addresses on the level of the network, one for each program; everything else is refused.** Not a process of its own without a network. *Why:* `evidence` runs in the activity worker and in the API, and stores inside the transaction of the locked goal (S05 §6.4, §9.2). A process without a network could not do that. The list covers both packages wherever they are loaded, and every other package in these programs too.

**The rule: a program that must reach an address outside may not load one of the two packages.**

| Program | May reach | Loads |
|---|---|---|
| Activity worker | Database, Temporal, the collector of §12.1. **Nothing else, names outside our own network neither** | Both packages |
| API, **and `revenueos-web`, which contains it** (S06) | The same | `evidence` |
| Agent worker (model calls) | The same; **later the one address of the model's provider** | Neither |
| Sender (S07), inbound worker (S08), the program that fetches in R11 | The same; **later the addresses of the mail and calendar provider that each needs** | Neither, **once Q-344 is answered, in one way or the other (no. 2)** |
| Every other program | What it needs, by name in its list | Neither |

**1. Model calls.** They do *not* run in the activity worker. Since S04 they have a program of their own, `revenueos-agent-worker`, with its own queue and login, and one activity, `call_model` (C, `agent_worker.py`). The activity worker hands over the work through Temporal and takes the answer from the database. So nothing has to move.
- **[P] It stays that way: the address of a later provider goes only on the list of the agent worker,** never on that of the activity worker.
- Today the agent worker loads neither package: they are not on the main branch, and in the work on S05 nothing that it imports loads them (read, not run). **But no check would notice a change:** the check of the imports permits both to all of `apps/workers`, and `evidence` also to `packages/orchestrator`, from which the agent worker imports. So the question must be asked for each *program* (N10-115).
- **One way in which it would happen soon** (X-65): `release.py` in `apps/workers` is one start check for the activity worker *and* the agent worker (C). S05 adds a comparison of the vocabulary's hash, with a function from `packages/evidence`. **This comparison stands only in the start of the activity worker, not in the common check** (S05 B7; its author knows).
- **A guard in each program with an outside address, now or as planned** (security reviewer): it starts before anything else, refuses to load `revenueos_evidence` and `revenueos_integrations`, also later and through another package, and ends the program. N10-115 alone looks only after the start and one task.
- **S10 builds none of it:** no address, no key, no adapter. **It is a condition for the end of D-62,** beside those that D-62 names itself (the owner's choice of a provider, OPEN-05; a spending approval; a new ruling): no real provider before N10-114 and N10-115 are green, for the agent worker too. As Q-214 for sources.
- *What stays:* the agent worker can read documents of goals with an open run (S05 §8.3), and what it sends to a provider goes out on purpose. The list limits *where to*, not *what*.

**2. Mail and calendar** (*found while checking*). Neither program exists yet, but by their designs both load `packages/integrations`: the sender all of the mail part (S07 §10, E5) and the writing half of the calendar, the inbound worker the reading half (S08 §8.1), the program of R11 the lists of both. With a real provider each needs an address outside. And already before that the package is closed by S05, and the mail fake, which keeps its memory in an SQLite file, does not fit into its list of permitted modules.
- **Q-344 [OPEN], a question for an ADR: may mail and calendar have a package of their own, `packages/channels`?** It leaves blueprint §15.1, which puts all adapters into `integrations`, and the blueprint wins until the owner has ruled. **Recommended: yes.** To be decided at the S07 gate, before S07 builds E5.
- *If yes:* ports, manifests, fakes, later the real adapters stand there. It loads neither of the two, **with a line of its own in the check of the imports.** `packages/integrations` stays what S05 makes of it. *Why not a rule for subfolders:* whoever loads a subfolder loads the package around it too.
- *What it costs:* another path in S07 E5 and S08 D6, one more line in the lists of CI. No code exists.
- *If no:* mail and calendar stay in `packages/integrations`, and the call to a real provider sits in a small program of its own that does not load the package that reads outside sources. Then sender and inbound worker have no address outside. *Its price, and why it is only the second choice:* one more step makes "result unknown" more frequent (S07 §7.2).
  - *The fakes then* (coordinator, a proposal for S07's gate; for the calendar mine): a fake is no product code for real mail. It lies outside the closed package, is loaded only in the profiles `test` and `local`, and the import check knows this one place.
- **No real provider for mail or calendar before one of the two is there.**
- *What stays:* a taken-over sender can hand any text to the adapter (S07 says so).

**3. Signing in** (*found while checking*). `revenueos-web` contains the API and so loads `evidence`; S09 §5.3 lets it call the identity provider. With the local fake nothing leaves the computer. **[ORC] For a real provider this one call moves into a small program of its own** (decided by the coordinator, open to the owner's objection)**,** which loads only `packages/egress` and hands back the bytes. Here one more step does no harm: a sign-in can be repeated. Not built in S09 or S10a; a condition for the first real identity provider, so for S10b if staging gets one (§11.1).

**4. A real source** gets a program that fetches: its own queue (S05 §5.1, `research_readonly`), its own list with exactly the approved addresses. It hands over bytes; reading them stays in the worker, which has no route out. Its adapter stands in a package of its own; the port and the invented source stay in `integrations`. Its own ADR and Q-214 come first. S10 builds none of it.

**What counts as a route:**
- **Names.** Looking up a name outside can carry data out. These programs get answers only for our own names.
- IPv6, UDP, the host itself, and the address at which a cloud machine gives out its identity.
- Storage by a private way: only our own buckets, otherwise it leads to a foreign one.

*S10a:* the programs run as containers from the images of §8.1 in a network without a way out; a small forwarder each for database and Temporal only if they stand elsewhere. *S10b:* the same lists in Terraform, for addresses and names. That a cloud's network is really closed can be shown only there (§8.3); how its rules treat names and the identity address is **unchecked**.

**What this does not hold:** the code can still write wrong things into the database or into Temporal, within the rights of its login. And a program with an allowed address can send anything there.
- **It is about code, not about data** (security reviewer). Facts that were read from sources reach the model's provider in prompts, by design. The policy and tool gateway governs that flow, not this list.
- **The collector is a way out too** (X-67). The activity worker may reach it, and with staging it sends to somebody outside. What it passes on is limited by its list of allowed fields (§12.1), and by nothing else. **So each of them has a bounded form: ID, number, a value from a closed list, code. Free text, and a value that does not fit, is dropped** (security reviewer).

**What S05 has until then** (the security reviewer: enough for its gate). It *notices* a connection, it does not prevent one: the check of imports and names in the two packages, and a test that watches the sockets. **That test takes samples,** by the form that exists today every 20 ms (C), so a short connection or a look-up of a name between two looks can be missed. Its author proposes a hook inside Python beside it, which is called for each connection, look-up and new process; it does not see native code. Both hold only as long as S05 has no real source, no credential for one, and invented data. Neither takes the place of the list above.

## 12. Seeing what happens

### 12.1 What leaves a machine

Before anything leaves, the 11 gaps of ADR-010 are closed, one test each: fixed texts instead of free ones, foreign loggers filtered, *values* checked and not only names, unknown fields thrown away, **each allowed field with a bounded form (§11.5),** a client's trace header ignored, FastAPI's own telemetry switched off, the unsalted hash replaced (SR-14, Q-132), `principal_sub` replaced (Q-131).

- S10a: one collector on this computer that writes to a file. A check refuses any other target (R, L1).
- Marks are planted in every input (goal text, address, reply, key, token) and must be nowhere in logs, traces, metrics, crash reports.
- **No tenant and no person as a label of a metric.** Traces carry the tenant as a field, never a text.
- The collector may be dead, slow or full: requests go on, and what was dropped is counted. **No alarm on law or safety rests on a sampled signal.**

### 12.2 Alarms

Each alarm has a planted cause in a test, a runbook and an owner. "Call" = wake somebody, "list" = next working day.

| Alarm | When | |
|---|---|---|
| Something was sent twice or without a right (S7) | Once | Call |
| **Something was sent after a settled opt-out:** a dispatch to this destination whose `checked_at` is later than the `settled_at` of the opt-out (V-07) | Once | Call |
| Record chain broken; `gone_back_at` set; epoch does not fit; list shorter than the number in the second place; **there the same number with another hash, or a lower one** | Once | Call |
| Rights differ from the catalogue | Once | Call |
| `journal_late`, `journal_stale` (effects wait); restorable time old | 60 s; 30 min in staging | Call; list |
| Oldest event or workflow task waits | 5 min | Call |
| `relay_database_degraded`: the relay had 5 rounds in a row in which the database failed and nothing was delivered. One per episode, without event or tenant (SR-160) | 5 rounds, at least 15 s | Call |
| Action needs a person; three unknown in a tenant | Once | List; call |
| `protection_held_up`: an opt-out, hold, end of a permission, withdrawal, stop or end of a role that is stored but not settled (every kind in `protection_settlements`). It names who holds it up | 30 s | Call |
| A gate held (`who_holds`, S4, S7) | 10 s | List; 5 min: call |
| Errors or slowness beyond the target | Two windows, short and long | Call or list |
| Request of a person near its date; erasing stands still | By S09 | List |
| Money: half, all of the monthly limit | Once each | List; call |
| Sign-in fails for everybody; certificate ends in 14 days | – | Call; list |
| No sign of life of the monitor | 5 min | Call (§12.3) |

Values are proposals (U); the 30 s are decided by the orchestrator, open to the owner's objection. Findings of the monitor keep their names.

**Why not "after an opt-out":** an opt-out is stored at once and waits for nobody. A send that was being checked at that moment may still commit just after it, rightly (S08 §3 C). Only after the settlement is every later one a fault. Without a settlement the alarm does not judge; the other line calls.

### 12.3 Who watches the monitor (Q-329)

- After each **complete** round the monitor sends a sign of life outwards: a number, the time, "looked at everything" yes or no. A round that could not check something is no sign of life.
- The receiver stands **outside** what it watches. If nothing comes for 5 minutes, *it* calls the person. So it also notices when the whole computer or account is gone.
- **It is also the second place of §5.2:** it keeps number, hash and time of the files of the last 30 days, calls if none comes for 5 minutes, and at once if a number comes back with another hash or a lower one comes.
- Once a month a test alarm goes to the real phone, and a person must confirm it. An alarm nobody has ever heard is none.
- S10a: the receiver is a second small program in another container. **That proves the logic, not that somebody is woken.** For staging: a service outside the account, or at least in the second account, and B10.

The monitor's login stays as narrow as it is: IDs, states, times. It gets the ages of journal, epoch and gates, and no content. Whether a watchdog may *end* a session that holds a gate too long is another question: Q-316, S07.

## 13. Runbooks and drills

New: `DEPLOY.md`, `BACKUP_RESTORE.md`, `SECRET_COMPROMISE.md`, `STUCK_QUEUE.md`, `PROVIDER_OUTAGE.md`, `MONITOR_SILENT.md`. The others of B §21 come with their stages.

**The restore drill starts on an empty machine** that has only the copy, the place kept apart and the file of the release (N10-89 a). Nothing of the old computer is there, also no second note that happens to lie beside the copy.

**"No runbook is considered valid until someone other than the author executes or tabletop-tests it"** (B §21). In S10a another agent runs them from the text alone, without questions to the author, and notes every place where it had to guess. That finds bad texts. **It does not replace a person** (B9), and the gate record says so.

## 14. Crash points

Each: kill at the point, start again, same command. The result must be the same as without the kill.

| No. | Killed | Expected |
|---|---|---|
| K10-1 | Journal: file announced, not written; written, not noted | Written now with the same bytes, also if the source row or the key has changed since; noted. One file, one number, the database "fits" in both cases |
| K10-2 | Journal: half a file | It has no final name, so nobody reads it; written anew; the chain of files stays whole |
| K10-3 | Restore after R2, before R4 | Closed. Old passwords open nothing, because no program passes the epoch check |
| K10-13 | While a copy that has reached its end date is deleted; also between the copy and its note | Never a copy without its note. A note left alone is cleared by the next run and never counted |
| K10-4 | In the middle of R5 or R6 | Goes on; every entry has one result |
| **K10-14** | R6: the goal is ended, not yet erased; ended and erased, the step not yet closed | State, row in `restored_goals` and row in `governance_log` are one transaction. The next run finds the goal `cancelled`, writes no second row, and erases; finds it erased and goes on |
| K10-5 | R7, half the approvals void or half the goals paused | The rest follows; none is used. **Each goal is a transaction of its own with its row; one that is done is not done again** |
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
| N10-04 | Restore for the wrong time, from another environment; a backup with one file missing or changed | R3 refuses the wrong time and names it; **R1a refuses the others, before anything is loaded** | SEC-02 | The check looks only at the exit code of the restore | yes | L+S |
| N10-05 | The operator steps are left out after a restore; one right too many; `lock-rights` missing | R4 refuses; no program starts | SEC-03 | The comparison runs before the steps, not after | yes | L+S |
| N10-06 | A password that was changed after a leak, tried after a restore to a time before it | Opens nothing | SEC-03 | R4 keeps the old passwords | no | L+S |
| N10-07 | **A person was erased in the gap** | Marked name and address nowhere in the database, before a program starts | SEC-04 | One order is taken out of the list | yes | L+S |
| N10-08 | Somebody opted out, asked for deletion or was put on hold in the gap | Suppressed, asked, held again | SEC-04 | Entry applied only after the start of the programs | yes | L+S |
| N10-09 | Stop, suspension, end of a role or person, withdrawn key in the gap | All in force again | SEC-04 | One kind of entry is left out | yes | L |
| N10-10 | Release, role given, approval, permission in the gap | **Not** repeated; not in the outside list at all | SEC-04 | The list also writes releases | no | L |
| N10-11 | Outside list: hole, wrong hash, wrong order, foreign environment, missing; **last three files cut off; one opt-out left out and all hashes computed again; an invented erasure order; signed with a key of another epoch, or a withdrawn one** (N10-120; a copy of the database is different: there the key before stays valid, §5.3, N10-89 d) | Restore stays closed and says which files | SEC-05 | The signature is not checked; the second place is not asked | yes | L+S |
| N10-12 | Outside storage away for 10 minutes | Opt-out, stop, pause, reject still get their answer; `journal_late` after 60 s, **and from then on no send, booking, tool or model call;** the result of a call that had started is stored; afterwards everything is there and goes on | SEC-05 | `written` is set before the file is there; the mark is also asked in T2 | no | L+S |
| N10-13 | **Approved at T, sent one minute later, restored, programs start** | 0 second sends in the provider's book. **The same with an old disk copy that nobody announced** | SEC-06 | Approvals stay valid; D1 does not ask for the mark | yes | L+S |
| N10-14 | Action made and sent in the gap; the same person gets a new proposal, **or an offer, an invitation or a cancellation under the exception of S08** | Refused for 30 days, also by direct SQL as the sender | SEC-06 | D1.9 does not read `recovered_touches` | yes | L |
| N10-15 | Hole in the list, **or only the tail,** and the provider has no list or says "cannot" | Tenant closed for sends. **Because of the sends it opens after 30 days or by a person; because of the replies only when they have been fetched or by the owner's decision** | SEC-06 | A list that ends is taken as complete | yes | L |
| N10-16 | Opt-out by reply in the gap, which the provider does not send again; **a reply without a clear word, which a person then answers; a bounce; the list is not complete; the fetching breaks off in R11; the same for a suspended tenant** | Found by fetching **in R11, suppressed and settled before R12;** the question is asked, and the answer is delivered, nothing is put aside; suppressed; without a complete list the tenant stays closed, `replies_unknown`; the same; stored and suppressed too, R11 closes and names it. **The window of 300 seconds: N10-110** | SEC-06 | R8 asks only for sent, not for received; **the restore command stores the item: the answer of the person is put aside; the messages are put aside as `outside_window`; R12 comes before the last message** | yes | L; real provider S |
| N10-17 | Session, sign-in, step-up, repeat key from before the restore is used | 401; refused; refused; as §6.3 | SEC-07 | The old secret file stays | no | L |
| N10-18 | Platform stop pressed in the gap; released in the gap; never pressed | Pressed in all three cases when the first program starts | SEC-08 | R10 trusts the restored rows | yes | L+S |
| N10-19 | The platform stop is released before R8 is complete, by one person where two are needed | Refused | SEC-08 | The command does not look at the open steps | no | L |
| N10-20 | Temporal is ahead of the database; behind it; empty; an old worker answers late | Every open goal goes on once, none twice, no orphan | SEC-09 | A wait stands only in Temporal | yes | L+S |
| N10-21 | The old database comes back while the restored one works | No program connects to it; the provider refuses its keys | SEC-10 | R0 only stops programs and closes no login | yes | L+S |
| N10-22 | Record chain after a restore; old export checked | Goes on behind the last outside number; old export stays valid | SEC-04 | The chain goes on from T, so a number exists twice | no | L |
| N10-23 | Kill at K10-1 to K10-7, K10-10, K10-14 | As in §14 | SEC-11 | A step notes "done" before it is done | yes | L |
| N10-24 | Drill with a time measurement: loss and duration | Both are in the record, with the size of the database | SEC-12 | The clock starts only when the restore command does, not at the outage | yes | **S** (locally only our own steps) |
| N10-71 | Opt-out begun before T and committed after it; entry whose row is already there; entry of a stop that was released later | There again; nothing; nothing | SEC-04 | "Every entry after T" | yes | L |
| N10-72 | Two restores one after the other, the second to a time before the first; numbers of stops start again | Each fact once; no entry stands for two stops; the files go on behind the last outside number | SEC-04 | Entries compared by running number only | yes | L |
| N10-73 | R6 without agreement; agreement to another list; order for a table or row that the catalogue does not allow; order without a decision in the database | Nothing erased; refused; refused; shown apart, erased only after agreement | SEC-04 | The list is applied like an opt-out | yes | L |
| N10-74 | The migration login writes a restore row while no step is open; it presses a platform stop then; it releases one while a step is open | Refused; allowed; refused | SEC-08 | The trigger looks only at the login | no | L |
| N10-75 | States of §6.3, one of each, moved on in the gap: "again" on an ended action; after a planned move; meeting asked for, booked, counted, made after T; hold without its reply | As in the table; "again" refused; "again" allowed after a move | SEC-06 | "Again" looks only at `restored` actions | yes | L |
| N10-76 | Goal paused, cancelled or completed in the gap; goal in each open state at T, **also paused or blocked before T out of `awaiting_approval`** | All open ones paused or as they were; each can be resumed by a person; one row for each that R7 changed in `restored_goals`, **the version as at T,** no event `goal.paused`; none works before. **The screen says "Paused by a restore", not the reason of the old event; after a resume and a normal pause it no longer says so; a goal that was `paused` or `blocked` at T never says so** | SEC-08 | Goals are left as at T; **the row counts without looking at the version** | yes | L |
| N10-77 | The mark is 61 s old, in the future, missing, `gone_back_at` set; written by app, agent or sender; app tries to take `gone_back_at` back | Wait `journal_stale`, action stays `authorized`, an opted-out one still ends; refused: no right | SEC-05 | "Older than 60 s" with the clock of the program | no | L |
| N10-78 | List lost for good; database released without the two conditions of §5.2 | Refused | SEC-05 | The restore treats "no list" as "nothing to do" | yes | L+S |
| N10-79 | A table without "in the list" or "not, because …" | Build red | SEC-04 | – (planted table) | no | L |
| N10-80 | **Two journal programs at once,** 100 rounds; one of them loses its lock in the middle of the round | 0 times "gone back", no number twice; the one without the lock writes no mark | SEC-05 | No lock; mark written on the other connection; one look instead of two | yes | L |
| N10-81 | Killed after the announcement; then the source row is changed, erased, the key changed | File n is written with the hash that was announced | SEC-05 | The file is made again from the rows | yes | L |
| N10-82 | **Row for a whole tenant ended** after R12, with a late list; ended twice; without a name; by app or sender; **`ended_at` on a row for one address, also by the migration login; day 31 with each cause, and with a cause that D1.9 does not know; `replies_unknown` and `list_lost` ended without `ended_as`, as `owner_decision` without a range, and with one; as `fetched` although the list was not complete, by the command; as `fetched` after R12, by direct SQL as the migration login; (X-69) two rows of two restores in R11; two providers, one has not answered; a request that begins one second too late, one recorded before `gap_to`, one not finished; `gap_to` empty; no provider at all; the gap or `ended_as` changed afterwards; `gap_to` filled by another login, or twice; the ingress sets `complete`; the owner's decision without its row in `governance_log`, with one from another transaction, with a hash that does not fit; (X-73) the fetching breaks off for good in R11, and the row is written then** | Ended, and the addresses of the list still refuse; all others refused, the last by the CHECK. **Day 31: only `sends_unknown` is open, all others refuse, also by direct SQL as the sender. Refused, refused, ended; refused by the command; refused by the trigger. Only the newer row ends; all the others are refused; the wrong hash is found by the check of the chain; the row has its `gap_to`, 300 s after the opening** | SEC-06 | CHECK taken away; end without the addresses; **the 30 days count for every cause; the gap is not asked for; the trigger does not ask for the step; it compares with the oldest T and not with the row; `gap_to` is filled only by the opening, so a later row never gets one; one provider is enough; "no provider" counts as "all have answered"** | no | L |
| N10-83 | Second place: same number with another hash; lower number; huge number; new list after "lost for good" | Call; call; a person chooses the note that counts; it goes on behind the higher number, and a restore from an older backup finds every opt-out | SEC-05 | It keeps only the highest number; the new list begins empty | yes | L |
| N10-84 | Tenant suspended before 0012; `UPDATE` of another column of `tenants`; suspended and set free in the gap; suspended by a restore | An entry; no row; suspended; no second entry | SEC-04 | 0012 writes no first rows; trigger at every `UPDATE` | yes | L |
| N10-85 | **Every value of `NotAllowedReason`, also one that nobody knows, × every caller:** tool asked for, tool run, plan, model call, step, deadline, end of a budget pause. Tenant suspended **and** stopped | No tool, no call, no error; only the last two pass over `held`, `stop_engaged`, `journal_stale`; for the suspended one nothing | SEC-05 | A value the gateway does not know counts as allowed; the stop is named before the suspension | no | L |
| N10-86 | The mark is missing for 2 minutes between the model's answer and the tool | No refusal recorded, no second paid call; the tool runs within about a minute after the mark is back | SEC-05 | The refusal is recorded; the goal sleeps an hour | no | L |
| N10-87 | A dump, a cluster copy, a write-ahead file, **a history file and a backup label,** each: without a note; one byte changed; the note changed too, but not signed by us (test key); a valid note of another copy or environment, **also an older copy with its own valid note;** one file more than the notes name. The changed copy holds a harmless marker that would act outside its database when it is loaded or started. **As a counter-check a good copy with all these small files** | Refused in R1a. **The marker never appears,** and no database was started. The good copy passes | SEC-02 | The check comes after loading; the note is read from beside the copy; history and label files get no note, then the good copy is refused; the note is not compared with R1 | yes | L; dump also S |
| N10-88 | The copy is exchanged between the check and the opening; **a write-ahead file is exchanged in the store while the database is already restoring; one is missing in the closed-off place and there in the store** | The checked bytes are opened, or it is refused; the exchanged file is never read; the restore stops and names the file | SEC-02 | It checks at the source and opens the source again; PostgreSQL is told to fetch from the store | no | L |
| N10-89 | (a) The old computer is gone; an empty machine has only the copy, the place kept apart and the file of the release. (b) The note is lost, the copy is whole. (c) The place kept apart cannot be reached. (d) The copy was signed with the key before the present one. (e) K10-13 | (a) The restore works. (b) Refused, and `backup_old` had already reported it. (c) Stops with the reason, nothing loaded. (d) Works. (e) Never a copy without a note | SEC-02, SEC-26 | The tool looks for the note beside the copy; `backup_old` counts copies without looking for the note; the note is deleted first | yes | L+S |
| N10-90 | (a) A send that was being checked commits just after the opt-out, before that is settled. (b) A send whose `checked_at` is later than `settled_at`, planted past the guard. (c) An opt-out without a settlement for 30 s, and a send after it | (a) No alarm. (b) Call. (c) `protection_held_up` with the holder; the alarm for sends says "not settled" and does not judge | SEC-26 | The alarm compares with the time of the opt-out: then (a) calls | no | L |
| N10-91 | A login that S10 makes or splits off (`revenueos_worker`, dispatcher) writes an event that is not on its list, above all `(goal, G, next version)`; one that nobody has entered in the policy writes any event | Refused at once; a pause meanwhile is stored | SEC-19 | The new login gets the rights and the policy row of the app login | no | L |
| N10-92 | **Now:** (a) the plan of a deployment names two relays; a second one is started by hand; (b) two relays, the database stalls for both; (c) an acknowledgement that changed no row; (d) one relay starts again. **Only when the count comes from the database:** (e) two relays, one event is slow at every try, only the *other* relay delivers | (a) The deployment is refused; the program runs. (b) Nothing is put aside, no attempt counted. (c) Does not count. (d) No healthy event is put aside. (e) Put aside after 8 counted tries, the others are delivered | SEC-19 | The check of the deployment does not count the relays; an acknowledgement counts without a changed row; for (e) the count stays in memory | no | L |
| N10-93 | The database stalls for longer than 5 rounds, then works, then stalls again; one short failure alone | One call for each episode, without event or tenant; none for the short one | SEC-26 | An alarm in each round; no alarm | no | L |
| N10-94 | **In the gap one of two contacts of a running goal was erased:** (a) both parts done; (b) texts done, the meeting still waited for; (c) a person had ended the wait; (d) the thread did not exist at T; (e) an action of this person was `dispatching` at T. After the restore the provider delivers the old reply of the erased person again, and one of the other contact; R8 reads the meeting anew | Marked name and address of the erased one nowhere before a program starts, in (d) and (e) too; the marks are there; the old reply is `set_aside`, `erased`, no text; the reply of the other one is worked on, their texts are unchanged. (a) No attendee comes back through R8. (b) Waits, with the start of the first order; the restore ends; **the wait ends, and the clean-up command carries out the part `meeting`: no attendee and no answer is left, the fact that R8 stored among them.** *A fact of another meeting is untouched.* (c) Not counted | SEC-04 | The list carries only the hash and no goal: the mark is missing and the old reply is stored; the start is taken from the calendar again; the function waits for "settled", which nobody can write; **the cause `restored` is accepted only during the restore, so (b) is refused for ever after R12; the order names the facts row by row: (b) ends in `order_incomplete` each time** | yes | L |
| N10-95 | **Who may erase again, and when (E23),** for every erasing function: (a) the clean-up login calls an order `restored` in R6, in R11 and after R12; (b) the migration login the same order in R6, in R7, in R11 and after R12; (c) R6 without `agreed`, with the agreement to another list, with one order more; (d) after R12 a left-over order without agreement and without decision, one whose opt-out is not settled, one with a send open; (e) in R6 the opt-out is not stored; (f) the clean-up login or app writes an order `restored`, or changes a cause; (g) the epoch row fits while R6 is open; (h) a copy from the middle of an earlier restore; (i) a program login reads or writes `restore_steps` | (a) Refused, refused, runs with every normal check. (b) Runs; refused three times. (c) to (g) refused each time, nothing erased. (h) The old step is `abandoned` and the old agreement counts for nothing. (i) No right | SEC-04 | The function looks at `current_user`, and the clean-up login gets the shortcut in R6; it gets the shortcut for a left-over order; any open step counts, not only R5 and R6; the cause alone counts as approved; the migration login runs a left-over order after R6 is closed | yes | L |
| N10-96 | **A tenant stop `restored` is released** by the approver login with a good confirmation: in R5 to R9, between R10 and R12, after R12; after a second restore, when the stop of the first was released long ago; the row of the newest restore names no stop; the reads are taken away | Refused; refused; **released;** refused until its own R12; refused; refused | SEC-08 | The trigger asks for any released platform stop; a failed look counts as "over"; the trigger reads `restore_steps` and fails for ever | yes | L |
| N10-97 | **R2 with a database whose epoch row fits:** a base backup started without the signal file; a dump loaded over the existing database. **And a copy from before 0012, which has no row at all** | The command stops with its message, erases nothing, builds anew, and then the row does not fit. **The old copy goes on: R6 and R7 work, while a program and the release of a tenant stop are refused until R10 and R12** | SEC-01 | R2 goes on because the last file is unknown; R6 then refuses for ever; **0012 writes the row `installed` in R4; "no row" counts as "over" for a tenant stop** | yes | L |
| N10-98 | **Whole goals were erased in the gap:** one in each open state at T, one already over at T, one with an action `dispatching` at T, **one with a model call open at T,** one made after T; beside it a goal that nobody had erased, a goal in which only one person was erased, and one with an order that was approved but not carried out | Each erased one: `cancelled`, no way back, the version as at T, **no event,** one row `ended` in `restored_goals`, one row in `governance_log`, no text left before a program starts; the one that was over gets no such row; for the one made after T nothing happens; the action keeps ID and key, and R8 assigns the send; the money of the open call is settled after R11. **The screen says "Ended: erased before the restore".** **The other three are not ended;** they come back as R7 says, the last order is left over, **and R11 names its goal: "Cancel it, then it will be erased". After that it is erased** | SEC-04 | R6 leaves such a goal running; R6 ends a goal that is not on the list; it ends one because of an order for one person, or one not carried out; **R11 says nothing about the last one; R6 waits for the open call** | yes | L |
| N10-99 | **The copy does not fit the old list of rows:** it has a message that was gone when the order was made; it lacks one that the order named; the part `meeting` was carried out, **or the whole goal erased,** but its meeting is `booked` without a check at T; one is counted at T; **one more meeting is marked "to be closed" after the agreement; the contacts are erased before the goals** | Everything of the goal or the person is erased, in all of them; the first meeting, **shown in R6 with the words about a lost count,** is closed as not counted, the counted one stays counted. **With the later mark: refused, nothing erased. The command keeps the order of §6.2** | SEC-04 | The items are taken from the outside list, **or searched before the last entry is in;** the closure is left out, and R6 stands still; **the hash covers only the orders** | yes | L |
| N10-100 | **Goals paused in R7 are resumed after R12,** on the real relay and the real workflow: from `accepted`, `planning`, `running`, `awaiting_approval`; one whose newest event was not yet delivered at T | The resume has version n+1, is delivered with a receipt, nothing is put aside; the goal works on, with model calls and tools. Versions 1 to `row_version` without a gap | SEC-08 | **R7 raises the version without an event: the resume is put aside, and the goal stands still** | yes | L |
| N10-101 | **A goal paused in R7 reaches its deadline while it is paused;** another one had reached it in the gap | `goal.failed` from `paused`, version n+1, its cause is the event n; delivered; the workflow ends | SEC-08 | R7 raises the version: the change finds no cause and fails at each try | yes | L |
| N10-102 | **A goal that waited for an approval at T;** one that was `paused` or `blocked` with this way back | Way back `running` for each, version and all else as at T; the first two can be resumed, and work on. Nobody can use the old approval | SEC-08 | The way back stays: the resume is refused for ever. The version goes up when only the way back changes | yes | L |
| N10-103 | **An old command with a version that fits by chance,** each with the old session and with a new one: (a) cancel, (b) pause, (c) resume, for a goal that R7 has paused; (d) the same resume, sent in the gap for a goal that was already `paused` at T, its answer lost; (e) cancel, pause, resume for a goal that R6 has ended; (f) approval of an action from before the restore; **a plan approval, as soon as a stage brings one** (none today, C); (g) a number from the gap that does not fit; (h) a window open since before the restore, with a higher version | **Old session: 401 each time, nothing changes.** New session: (a) `cancelled`, one event, delivered. (b) "No change", no event. (c), (d) resumed, as a person now wants it; what was approved before stays void. (e) "No change"; 409; 409. (f) 409, refused by the state. (g) 409, version. (h) Shows the state of now after the new sign-in | SEC-08 | A command looks only at the version: then a resume wakes an ended goal, and a plan approval works on a paused one; the old session stays good | yes | L |
| N10-104 | **The trigger on `goals` and everybody else:** the app pauses and resumes a goal with no restore running, and in R11; the app calls the helper function; the look of the helper fails; an erasing function empties the text of a goal, as the clean-up login after R12 and as the migration login in R6; **the restore command loses its tenant before the commit** | Both work, each time. No right. **At the commit without a tenant: refused.** Only the change of the migration login is refused, the app goes on. The text is empty, no row in `restored_goals` | SEC-08 | The look stands before the comparison of `session_user`: every pause fails; **both stand in one condition with `AND`: the same;** `current_user` is asked; the trigger fires for every column: the erasing stops; **"no goal found" counts as right** | yes | L |
| N10-105 | **The two changes of §6.6,** by direct SQL as the migration login: R6's change in R5, in R7, in R11, without a restore; R7's change in R6, also for a goal on R6's list, and in R8; R7 cancels a goal; R6 pauses one; the kinds exchanged, **`paused` for a change of the way back alone;** change without row; row without change; a row `ended` or the change for a goal that is not on the list, whose order was not carried out, or is for one person only; the version changed too; the epoch row fits | Refused each time, and goal and row are as before. The two right ones work once; a second time refused | SEC-08 | Any open step counts; the kind is not compared; the list is not asked; the deferred look is missing | yes | L |
| N10-106 | **The catalogue before R10, and the log:** the trigger is switched off between R4 and R10; its function is replaced; FORCE row security is ended; the trigger is switched off and on again in between | Found each of the first three times, with its name; no epoch row, no program starts. **The last one the comparison does not see; the log does (F10-5),** once before R10, once between R11 and R12, once right after R12: then the stop is pressed again. **No password stands in the log: each of its statements that sets one holds a value that begins with `SCRAM-SHA-256$`, and none of the new passwords is found in log, record or list of processes. A sign-in with `md5`, and a program whose server has the wrong certificate: refused** (F10-10) | SEC-03 | Only the comparison after R4 runs; it looks whether the trigger exists and not at `tgenabled`; **the log is not read; the migration login can write to it; the password is sent as text; as MD5; the program does not check the server** | yes | L |
| N10-107 | **Meetings that moved on in the gap:** (a) `requested`, its booking had started at T; (b) `requested`, its booking started in the gap; (c) booked at T, start still to come, moved in the gap; (d) booked, its start lies in the gap; (e) counted at T, cancelled in the gap; (f) a fact that changes nothing; (g) a meeting that the calendar does not know; (h) one whose person is erased between R8 and the work of the monitor; (i) (e) for a suspended tenant, which is active again after R12 | After R7 and R8: no event, versions as at T, the facts are stored, open. In R11, found by the monitor, **although Temporal is empty:** (a) `booked` by S07's look-up. (b) Stays `needs_person`, named to a person, never counted; **N counts it until a person closes it.** (c) New times. (d) Checked from the stored read, counted. (e) Reversal. (f) Only the claim, no event. (g) No fact, nothing open. (h) Not open, nothing of the person. Each event is delivered, nothing is put aside. (i) R11 closes and names it; "not checked since the restore"; later the same look finds it, reversal | SEC-06 | **R7 raises the version of the meeting: its booking is put aside;** R8 writes the reversal itself and is refused; **the monitor looks only for meetings whose start is over without a check: (c) and (e) are never found; the worker reads anew, and the old read stays open for ever; a read without a fact counts as open; the suspended tenant holds up R11** | yes | L |
| N10-108 | **Closures of meetings:** in R5 one from the list with each reason, one whose person came into being after T, one that is in no entry; in R6 one from the agreed list, one that is not marked there, one with the reason `doubtful`; outside a restore by the migration login; by the approver login as always and without a person; a row with neither | R5: stored with person and restore; stored with the restore alone; refused. R6: stored; refused; refused. Refused. Stored; refused. Refused. **A meeting closed as `doubtful` in the gap is not counted after the restore** | SEC-04 | 0012 lets only the closures of R6 pass: R5 stands still; the list leaves out `doubtful`; the look at the restore stands in one condition with `session_user`: the approver can close nothing | yes | L |
| N10-109 | **A hold whose reply is gone:** a person presses "Treat as opt-out"; tries to lift it by the route of S08 and by direct SQL as the approver; R11 fetches the reply with the same event ID, and with another one, and the person answers "no"; a hold on a domain | Opt-out stored and settled, no review, no `reply_reviewed`, nothing put aside. Refused twice. Both holds end; only the new one ends. No button; named in R11 | SEC-04 | The button goes the way of S08: refused, or its event is put aside; "no" leaves the restored hold open although the ID is the same | yes | L |
| N10-110 | **Fetched messages:** (a) a delivered message with the mark "fetched", in header, field and body, during R11; (b) direct SQL as the ingress: the mark without a request, with the request of another provider, of another tenant; (c) a message from 301 seconds before the oldest T, one from 299 seconds before it that is not in the copy, **and one from before T that is in it;** (d) the same event ID fetched and then delivered, and the other way round, **each time with other bytes, once with an opt-out in the second;** (e) the mark set by an UPDATE on an existing row; (f) fetching before R11 and after the release of the platform stop; (g) the ingress writes a request; (h) **a normal webhook with no restore anywhere;** (i) control: a reply 3 hours old, in the range; **(j) a message from after the request stands in the list, the fetched copy is looked at first, then its webhook comes; the same with an opt-out in it, and without a webhook until the next request; the provider's clock is 5 seconds ahead; (k) a message that cannot be read, without a time and once without an event ID; a fetched one that is erased later; (l) direct SQL as the ingress: the reference without a time, with a time before and after the bounds; a fetched row without the reference as `received`; (m) the last list holds a new message from before the request, then only one from after it** | (a) `outside_window` as always, no mark. (b) Refused three times. (c) `outside_window`, its opt-out counts; **`received`; a repeat, nothing new is stored.** (d) One item each, **no connector stopped,** the opt-out counts. (e) Refused. (f) Refused twice. (g) Refused. (h) Stored as always. (i) `received`, the question is asked. **(j) No row from the fetching; the opt-out counts before the webhook; then `received`, worked on, one item. (k) `set_aside`, `unreadable`, once, also after a second request; the connectors stop; then `set_aside`, `erased`. (l) Refused each time. (m) R11 stays open and asks again; then it can close** | SEC-04 | Each one alone: a mark without a request is taken; the provider is not compared; no lower bound; **the bound is T and not 300 seconds before it; the event ID is looked at only after the time;** the end is the end of the old database: a reply from the dead time is set aside; **the hash is compared: every connector of the customer stands still;** the look asks nothing about R11; **the fetched copy of (j) is stored: its webhook is worth nothing; the text of (j) is not searched; the narrow CHECK: (k) is refused, and R11 never closes; the trigger does not compare the time; R11 closes after the first request;** **it asks for R11 before it asks for the mark, and the ingress lacks the function: (h) is refused** | yes | L; real provider S |
| N10-111 | **The number that the customer sees:** one meeting known and open, two in the calendar that came into being after T; a person closes the first; the operator ends the row; an incomplete list with 0 found, and with 2; **a meeting `requested` at T whose booking started in the gap; a second restore while the row of the first is open, then a third; the operator ends the newest row;** another customer beside it; the app reads the new table directly | "3 meetings"; "2"; the sentence is gone; **"The calendar's list was not complete …";** "at least 2"; **counted once; each meeting once, also those of the first period; after the newest row is ended no other is open, and the sentence is gone (X-60);** only their own number; refused | SEC-06 | N without the second number; **the list is compared by event ID: the booking from the gap counts twice; both rows are added; closures are not asked for;** the row goes down by itself; "complete" is not stored; **the beginning is worked out from the time of the restore; the older rows stay open;** the function takes a tenant as input | yes | L |
| N10-112 | **Every line of §20.2 and of S05 §8.7 with the real login and its real rights:** the statement of the last column, with no restore anywhere, and those of a restore in their step | Each one is stored. The triggers in the database are those of §20.2 **and S05 §8.7, the policies that name another table those of §20.3 and S05 §8.7,** no more and no less, each trigger with the rights it runs with | SEC-03 | **Each right of the table taken away, one at a time: this one statement fails and the test turns red;** **where the owner role fires it, its policy taken away (X-55); each entry of the table in §20.3 no. 2 taken away, for reading, inserting and changing (X-57);** a trigger or a login without a line; the test writes as the owner of the tables where a program does; the look at `restore_steps` before the comparison of `session_user`: an opt-out fails | yes | L |
| **N10-113** | **Each function with the owner's rights (§20.3), called in its real way by its real login, once so that it must say "yes" or do its work, once so that it must say "no" or refuse;** the same with another tenant set and with none | As in the last two columns of §20.3, each time. Where a row must always be there and none is seen: an error, never "no" | SEC-03 | **Each policy of §20.3 taken away, one at a time: the case that must say "yes" turns red;** a function that always says "no"; the error is left out; only the refusal is tested: everything is green although nothing works | yes | L |
| **N10-114** | **A connection from where the two packages run** (§11.5). A small probe starts inside the running container of the activity worker, of the API and of `revenueos-web`, with the same image, user and network. It tries a listener of ours outside the allowed network by IPv4, IPv6, UDP and by name; a name that only our own outside name server knows; the host; the address that gives out an identity; another program of ours that is not on the list. **First the control:** the same probe from a container with a way out reaches the same listener. Then the program itself does one normal task | Control: it arrives, the name is asked for. From the three programs: every try fails, **and listener and name server have recorded nothing.** The normal task succeeds: database and Temporal are reached. **A mark in a log field and in a trace field of the activity worker never arrives behind the collector** | SEC-19 | The container also gets the network with a way out; the list says "all"; only IPv4 is closed; names outside are answered; the listener is off, so that every try "fails": the control must be red | yes | L; the cloud's own rules **S** |
| **N10-115** | **What each program has really loaded** after its start and one normal task, **and a load that comes only later:** one with an address outside on its list, now or as planned (agent worker, sender, inbound worker, fetching program), has one of the two packages, directly or through another one; its image holds one; a program without a list; Terraform with a rule "to everywhere" for one program | Red, with program and package; control: the activity worker has both, the API has `evidence` | SEC-17, -19 | **The agent worker loads `evidence` through `orchestrator`: the check of the imports stays green, this one is red, and the guard ends the program; the guard is missing, or starts after the first import;** one image for all workers; only one program is looked at; an empty list counts as "nothing to check" | no | L |
| **N10-116** | **The round of the journal, and the policies for writing** (X-57): (a) another program holds the row of `journal_head`; (b) the row is missing; (c) the policy for UPDATE on `journal_head` is taken away; (d) that on `journal_files`, for the auditor login and in R5; (e) each policy for INSERT that R4, R5 and R10 need; **(f) one planted row in each table that the outside list is made from (§5.2), then one round (X-64)** | (a) The round is skipped, no finding. (b), (c) `journal_head_not_seen`, a call at the first round; nothing is claimed. (d) An error, the file is not `written`, R5 stops. (e) The step stops and names the table; no program starts. **(f) Each planted row stands in the file** | SEC-03, **-05** | **"No row" counts as "not free": every round is skipped without a word;** 0 changed rows count as done; **the auditor's policy for reading is taken away for each table of (f), one after the other: each time its row is missing in the file, and the test is red** | yes | L |
| **N10-117** | **A second restore from a copy out of the middle of the first** (X-58): (a) copy taken in R11 of the first; **an opt-out from between T1 and T2 had not been fetched,** a mail to this person is approved anew after R12; (b) copy from before the end of the first R8: a send and a booking from the first gap; (c) copy from between R2 and R4 of the first, **once while the first is still open and once when it has ended well *after* T2 (X-63);** (d) a third restore; (e) the first restore had ended **before T2, once 4 minutes and once 6 minutes before by the record outside, once 6 minutes but without the second time;** (f) the provider cannot go back to T1; (g) the command writes a later oldest T; **(h) a fetched message from 301 seconds before the oldest T, so from before the first restore's time** | (a) Every tenant has `replies_unknown` from R8 on; asked from one hour before T1; **the opt-out counts before R12, the mail is refused;** then the row is ended. (b) Both assigned. (c) T1 comes from the record outside, **both times.** (d) From T1 on. (e) **4 minutes, or without the second time: from T1 on; 6 minutes:** from T2 on. (f) The rows stay: closed for sends, **also on day 31; R11 shows provider, range and reason.** (g) Refused. **(h) Set aside, not worked on; an opt-out in it counts** | SEC-04, SEC-06 | **T instead of the oldest T: R11 closes, and the opt-out is missing without a word;** the lower bound of the trigger stays T2: the message is refused; the row is not written in advance; R11 closes with the row alone; only the database is asked: (c) is red; **the record is asked for its state of today: the second (c) is red;** restores that had ended count too: (e) goes back for ever | yes | L; real provider S |
| **N10-118** | **The conditions of the security reviewer on fetched messages:** (a) the provider's time is **one second after the moment when our request was recorded** (not after T); (b) its webhook comes afterwards; (c) direct SQL as the ingress: an opt-out from a message that is not stored without "fetched", without the ID of the request, without the event ID, each alone; (d) a fetched row without the reference as `received`, `applied`, `ignored`; (e) the provider's time changed after the insert, by the ingress, the inbound worker and the migration login; (f) a readable message whose event ID is longer than 64 signs or has other signs; (g) an opt-out in an item that is `set_aside`; (h) a message from just before the way in was opened, whose webhook was refused: its clock is 5 seconds ahead and it stands in the list only after 60 seconds; last request 299 and 301 seconds after the opening; **(i) direct SQL: app, approver, inbound worker and the migration login each write an opt-out with the source `fetched`; (j) an item that is `set_aside` is a delivery report, then a change in the calendar; (k) an entry `fetched` whose request nobody finds; (l) a person answers "no" to a `set_aside` item that holds an opt-out** | (a) Not stored, no text anywhere; an opt-out in it counts at once, and its entry names request and event ID. (b) `received`, worked on: no repeat. (c) Refused three times. (d) Refused three times. (e) Refused each time. (f) Stored once, `unreadable`, under the hash of its bytes; R11 can close. (g) It counts; no receipt, no fact, no send follows. (h) R11 stays open; it is there and worked on. **(i) Refused each time. (j) No receipt, no fact, no state of an action or a meeting changes, no hold ends. (k) Stored, and R11 names it. (l) The hold may end, the suppression stays; the screen had shown how the item came** | SEC-04 | **Each one alone: the message of (a) is stored; its event ID is marked as seen, and (b) is a repeat, once because the look for the event ID also reads `source_ref` of the suppressions; its opt-out is lost; an entry with one of the three fields empty is accepted;** (d) is accepted; the time can be changed; (f) is refused, and R11 never closes; R11 closes after 299 seconds; **only the program holds (i); (j) is worked on; (k) is not named** | yes | L; real provider S |
| **N10-119** | **What turns up after R12** (X-68, X-72, F10-2, F10-9): on day 5 a late run for one row, **once open and once ended by the owner on day 2, with a mail to this person approved since:** an opt-out, a normal reply, a delivery report, a change in the calendar; **a message from before the gap;** a message newer than the gap whose webhook comes later; one with an opt-out and without a time; a found file with an opt-out and an order for erasing, once signed with a wrong key; the file twice; **a file with a withdrawn key, then a webhook signed with it; with the end of a role, then this person acts in the old session; with a stop of a connector, of the tenant and of the platform, each once more after a person has released it; with a suspension, after a stop of this tenant was released since R12 (X-85); with a hold (a) whose reply a person answered "no" in R11, (b) whose reply is here and not answered yet, then "no", (c) whose reply is not here, (d) whose reply has only an answer to `thread`, and its own hold is for another address (X-87); with the end of the last supervisor; with the end of a role that was given again after R12, and a suspension that was lifted since;** direct SQL as the ingress: a late row as `received`, one with a time outside the gap; a late request while R11 is open, **for a row without `gap_to`, without its row in `governance_log`, with one from another transaction,** by another login; the late run tries to end the row as `fetched` | The opt-outs count at once, each with its origin, **for the ended row too: the approved mail is refused;** the rest is `set_aside`, nothing is set off; the newer one is not stored, and its webhook is `received`; the one without a time **and the older one** are named. **401; refused, the session is over; all three in force, open effects settled, the restore still counts as over, and the second time nothing is pressed; suspended; (a) and (b) named, the address is free after "no", (c) and (d) hold; held, the session is over; the last two are named and not carried out.** The order is named and not carried out; the wrong key refused; nothing twice. All direct tries refused; **no row changes its state** | SEC-04, -06 | The newer one is stored: its webhook is a repeat; a late opt-out without a request ID is refused and lost; `received` is accepted; the order is not named; the opt-out gets a second entry; a late request ends the row; **the trigger asks for an open row; only opt-outs are carried out from the file; the later act of a person is overwritten; the release of a stop counts as the lifting of a suspension; an old release keeps a late stop from counting; the answer in R11 does not count for the hold; any answer counts; the old session goes on; no trigger asks for the row in `governance_log`** | yes | L; real provider S |
| **N10-120** | **The list of keys** (F10-1): a second restore reads files of both epochs; a file of epoch 2 signed with key 1; key 1 stolen and used behind its last file; a leak in the middle of an epoch; the journal program tries to enter a key; an entry without a name; the list of keys is gone | Both epochs are read; refused; refused; the old key counts up to the new first file; refused twice; treated as "list lost" | SEC-05 | One key for all files: either epoch 1 cannot be read, or key 1 signs for epoch 2; the journal program may write the list | yes | L+S |
| **N10-121** | **A connector started in the gap** (F10-3): it is not in the copy; the other providers give complete lists; then a restore without such an entry | The tenant has `replies_unknown` with `owner_only`; `fetched` is refused; the connector is not made again. Control: ends as `fetched` | SEC-06 | R8 does not read the entry: the row ends, and nobody knows that a provider was not asked; the entry is applied | yes | L |
| **N10-122** | **The last supervisor was ended in the gap** (F10-4): the end is refused; the person signs in, asks for a step-up, by the screen and by direct SQL as the login identity; **by direct SQL once with an empty tenant setting and once with that of another tenant; a direct call of the function by the identity login and by app (D1); a sign-in and a late hold at the same moment, in both orders, then the next request of the new session (X-76);** the operator ends the hold; the person enters a second supervisor, who ends the first; a second restore from an older copy | Refused each time, with the reason on the screen; then everything works, and the end is stored; held again. **The call: no right. The next request: 401. Another person signs in all the while** | SEC-04 | Only the program holds it; **the look uses the setting of the caller; PUBLIC may call the function; only the insert of a session asks for the hold;** the hold can be ended only by a supervisor: the company is locked out | yes | L |
| **N10-123** | **Entries that the copy should have** (F10-6): an invented end of a role from an hour before T, a real one from after T, one from 2 minutes before T | All applied; only the first is marked and shown before R12. *Limit:* an invented entry from less than 5 minutes before T is not marked. It is applied like the others and can only refuse | SEC-05 | Nothing is marked; what is marked is not applied | no | L |
| **N10-124** | **The two clocks** (X-63): record and server 6 minutes apart in R1, then in R2 | The restore stops both times | SEC-04 | Only measured, not stopped | no | L |
| **N10-125** | **`journal_files`:** back from `written` to `announced`; another column changed with the step; the step by app and monitor | Refused each time | SEC-05 | The trigger is missing: the policy alone lets the first two through | no | L |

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
| N10-69 | All paths of the lock list at once with two copies of each worker. *Two relays run here on purpose: the case looks only for deadlocks, not at the count of SR-160, and the check before a deployment does not apply to a test* | No deadlock | SEC-29 | One path takes the row before the gate | no | L |
| N10-70 | All workflows ended at random moments, 100 rounds | Same end state as without | SEC-09 | A timer without a time in the database | yes | L |

## 16. Tests (S10-SEC-…)

The security reviewer writes the binding list before code. GATE = in every gate run, for S10a in every rehearsal; MUT = planted fault must turn it red; KILL = with kills; **EXIT-S = belongs to the exit and is BLOCKED until it ran in staging. +S = not in the exit, but also needs staging:** after a local run the record says "rehearsed, BLOCKED for staging", never "passed".

| ID | Marks | Proves | Cases |
|---|---|---|---|
| SEC-01 | GATE MUT EXIT-S | A restored database is noticed | N10-01 to -03, **-97** |
| SEC-02 | MUT EXIT-S | The right backup, whole, **and checked before it is opened** | N10-04, -87 to -89 |
| SEC-03 | GATE MUT EXIT-S | Rights and passwords after a restore; without a superuser | N10-05, -06, -59, -106, -112, -113, **-116** |
| SEC-04 | GATE MUT EXIT-S | Taken away stays taken away; erased stays erased, and only after agreement | N10-07 to -10, -22, -71 to -73, -79, -84, -94, -95, -98, -99, -108 to -110, **-117 to -119, -122, -124** |
| SEC-05 | MUT EXIT-S | The outside list and the mark | N10-11, -12, -77, -78, -80, -81, -83, -85, -86, **-116, -120, -123, -125,** K10-12 |
| **SEC-06** | GATE MUT EXIT-S | **Nothing is sent twice** | N10-13 to -16, -75, -82, -107, -111, **-117, -119, -121** |
| SEC-07 | MUT | Good only once | N10-17 |
| SEC-08 | GATE MUT EXIT-S | Starts stopped, goals paused; a person releases | N10-18, -19, -74, -76, -96, **-100 to -105** |
| SEC-09 | GATE MUT KILL EXIT-S | Temporal can be thrown away | N10-20, -70 |
| SEC-10 | MUT EXIT-S | The old database stays shut out | N10-21 |
| SEC-11 | KILL EXIT-S | Restore with kills | N10-23, K10-1 to -7, -10, **-14** |
| **SEC-12** | **EXIT-S** | **Timed restore. Local run: only "rehearsed"** | N10-24 |
| SEC-13 | GATE MUT EXIT-S | Older release on a newer schema | N10-30 to -32 |
| SEC-14 | MUT EXIT-S | Events and histories when going back | N10-33, -34 |
| **SEC-15** | KILL **EXIT-S** | **Timed rollback under load. Local run: only "rehearsed"** | N10-35, -36, K10-8 |
| SEC-16 | GATE MUT | Images and list of parts | N10-37, -38 |
| SEC-17 | GATE MUT | Terraform, checked without an account; nothing reaches an account | N10-39, -41, **-115** |
| SEC-18 | BLOCKED until staging (H6) | Who may deploy, and only what is signed | N10-40, -42 |
| SEC-19 | GATE MUT | One program, one login (S02-SEC-58, S03-SEC-58); **no route out where sources are read (§11.5)** | N10-50, -51, -91, -92, **-114, -115** |
| SEC-20 | GATE MUT | Profiles | N10-52 |
| SEC-21 | MUT +S | Entrance, limiter (S01-SEC-80, S02-SEC-59) | N10-53, -54 |
| SEC-22 | MUT KILL +S | Changing secrets | N10-55, K10-9 |
| SEC-23 | MUT +S | Temporal with sign-in (S03-SEC-59, -62) | N10-56, -57 |
| SEC-24 | MUT +S | Emergency access | N10-58 |
| SEC-25 | GATE MUT +S | Nothing personal in what is sent; ADR-010 gaps 1 to 11 | N10-60 to -62 |
| SEC-26 | MUT +S; N10-65 EXIT-S | Alarms; the backup can really be restored, also from an empty machine | N10-63, -65, -89, -90, **-93** |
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
| Outside list | IDs, hashes of addresses: personal. **For one erased person also in which goal** | Outside the database; the bytes of one file also in `journal_files`, until it is written | Longer than the oldest backup; Q-325 |
| `sign_in_holds` | ID of a person, name of who decided | Database; class `proof` | As the ends of roles |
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
| G0 | Rulings, IDs, ADRs "restore" and "going back", section in ADR-003, data map, runbook texts | **B1**, answers to Q-317 to Q-330, Q-333, Q-340, Q-342 to Q-344 | `docs/decisions/S10-*`, `docs/architecture/{ADR_QUESTIONS,S10_*,adr-0NN-*}`, `docs/security/PRIVACY_DATA_MAP_S10.md` | S09 gate |
| G1 | Images **(which packages each one holds, §11.5; the split of what `apps/workers` needs with its owner)**, list of parts, scans, comparison of two builds | Registry, signature: B2, B8 | `infra/images/**`, `tests/ci/check_images.py`, rows `sbom` in `Makefile` | – |
| G2 | Terraform with rules and stand-ins, **a list of addresses for each program,** never applied | Plan and apply: B1 to B5, B8 | `infra/terraform/**`, `tests/ci/check_terraform.py` | – |
| G3 | Epoch, check at each connection, outside list, migration 0012 (`database_epochs`, `journal_files`, `journal_entries`, `journal_head`, `tenant_status_changes`, `recovered_touches`, `restored_goals`, **`provider_fetches`, `restore_unknown_meetings`, `sign_in_holds`,** `restore_steps`, `schema_compat`), signing, second place, more rights for the auditor role, reading of `journal_head` for app, agent and sender; **the cause `restored`, the triggers for it and the changed erasing functions (E23); the triggers on `goals` and `restored_goals` with their helper, and their lines in the comparison of the catalogue (E24, §6.6); test helpers that change the state of a goal with the migration login; `meeting_closures` with the restore and its trigger (X-38); the columns and the trigger for fetched messages; the function for the number of open meetings; the policies of §20.3; the tests of §20.2 and §20.3** | Storage that nobody can overwrite: B2. **Owner's review of the rights before the merge** | `packages/persistence/**`, the `revenueos-audit` command (S9, path as there), `infra/local/s10-operator.sh` | G0 |
| G4 | Backup and recovery to T on throwaway stacks, checks R3, R4, run without a superuser | Managed database: B2, B4 | `infra/restore/**`, `tests/fixtures/restore/**` | G3 |
| G5 | Steps R5 to R12, **the program that fetches in R11 (X-43),** comparison with the fakes, change of D1 (mark, `recovered_touches`), the mark in `lock_goal_for_effect` with a wait of 60 seconds, end of approvals, pause and end of goals **with the second function in `goal_writes.py` and its check in the build,** ending of a tenant row | Real provider lists: B16 | `infra/restore/reconcile/**`; trigger of S07 with its author | G3, S07, S08 |
| G6 | `schema_compat`, looser list of numbers in the API, comparison with declared rights, switch for new events, drill | The same with the deployment service: B2, B8 | `role_catalog.py` in `packages/persistence`, `store.py` in `apps/api` (one constant), `tests/failure_injection/test_s10_rollback.py` | G0 |
| G7 | **The networks of the programs without a way out (§11.5, N10-114),** split relay, role of the worker, entrance, limiter, profile `staging` still refused | TLS name, web firewall: B2, B5. **Owner's review of the rights** | `relay.py`, `dispatcher.py` in `apps/workers`; `infra/edge/**`; a new file for the limiter in `apps/api` | G3 |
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
| **B §15.1: `integrations/` holds all adapters** | **Open, Q-344:** mail and calendar in `packages/channels`. Until the owner has ruled, the blueprint wins | The package that reads sources has no route out, §11.5. **For an ADR, at the S07 gate** |
| S7 D1.9 reads only dispatches | Also `recovered_touches`, and the mark of §5.1 | **A seam with S07** |

### 20.1 Seams: what other stages must change

**Agreed between the authors, decided by nobody else.** E1 to E4 and E16 to E18 stand in S07 §14.1 (since v0.2.6 with the words of S10 v0.3), E4 to E11 and E19 in S08 v0.16 and S09 v0.18, **E23 and E24 in S09 v0.18;** the new words of E3 go to the author of S07. E12 to E15 are still proposals. **S10 builds all of it, with migration 0012.**

| No. | What | Where | Who changes it |
|---|---|---|---|
| E1 | Rule D1.9 (nobody is written to twice within 30 days) also reads `recovered_touches` (§6.3), **for every purpose, also the exceptions of S08, and also a row for the whole tenant;** it counts for the limits. **New: the row for a tenant is a wait, `closed_for_sends`, and does not end the action; only this row can be ended. It refuses every address as long as `ended_at` is empty; only with the cause `sends_unknown` does it also stop counting after 30 days. With every other cause it never ends by time.** The sender's login may read it, **`cause` too** | S07 §4.3 D1.9, §4 rights; the change itself comes with migration 0012 | Author of S07 the text; S10 G5 the migration |
| E2 | Actions that were `proposed`, `awaiting_approval` or `authorized` become `requires_human`, reason `restored`; an approval ends with it. **"Again" is refused for every action older than the newest epoch of the kind `restored`** (§6.3) | S07 §7.1 states, §7.4, contract | Author of S07 |
| E3 | The restore command may write a stop with the reason `restored` into `platform_stop_events` and `stop_events`. `source_ref` = epoch and number of the first entry (§6.2)**, in both tables, with a unique key; `platform_stop_events` gets column and key with 0012 (X-86)**. While the restore has an open step, no platform stop is released. **New: a tenant stop with this reason only when the restore is over (§6.2); the trigger does not read `restore_steps`** | S07 §4.1, §8 | Author of S07; **the key for the platform is new in v0.19** |
| E4 | A look-up of everything sent in a period, not only by `operation_key`: `list_sent(from, to)` in the adapter and the fake | S07 §10, `EmailPort` | Author of S07; S08 the same for the calendar |
| E5 | Fetching what came in during a period (Q-287) is also used by the restore, **in R11, with the login of the ingress, by the way of a webhook, with the first event, without the window of 300 seconds, only for what refers to our own recorded request in R11; the list is complete or says "cannot"** (X-35)**; what is newer than the request is searched and not stored; each entry has the provider's own time (X-49)**; **asked from the oldest T on (X-58); the entry of an opt-out from a message that is not stored has the source `fetched`, with request and event ID in `source_ref`, held by a CHECK of 0012 on `suppression_entries`; only the login of the ingress may write this word; a late run after R12 with a request of its own, for a row open or ended, everything `set_aside`; the start of a connector becomes an entry of the outside list** (§6.3); the fake can do it | S08 §1, §6.4, Q-287; **S07 §4.1: one more word for `source`, no new column** | Me; **the author of S07 the word** |
| E6 | The auditor role reads the columns for the outside list, **`platform_stop_events` among them, with its policy (X-64); `webhook_connectors` for the start of a connector; for the check of the chain of `recovered_touches` ID, `cause`, `ended_as`, gap and decision, no address** | S09 §4.2 | Me; owner's review of the rights |
| E7 | The chain goes on behind the last *outside* number, with an entry for the lost ones; `verify` knows this entry | S09 §9.3, §9.6 | Me |
| E8 | "End all sessions of all tenants" and "new secret file" as one operator command | S09 §4.3, §5.2 | Me |
| E9 | A restored end of the last supervisor is refused by I2: it goes to a person, **and the sign-in of this person is held (`sign_in_holds`, F10-4)**; Q-317 | S09 §4.1 I2, §5.2 | Me |
| E10 | The erasure command takes an order from the outside list whose row in the database is gone, **by the rule of E23** | S09 §9.2, I3 | Me |
| **E23** | **Who may erase again after a restore, and when** (§6.2): the shortcut only for the migration login in R5 or R6 before the new epoch row; an order that is left over only with every normal check, the approval among them; the caller by `session_user`. **New: for a whole goal the shortcut also leaves out "no model call open" (X-28); the hash covers the meetings to be closed (X-26)** | S09 §4.2, §9.2; the functions are changed with 0012 | Me; **owner's decision with 0012** that the migration login runs R6 |
| **E24** | **R6 ends a goal that had been erased, and R7 pauses goals: without an event and without a new version** (§6.2, §6.3, §6.6). *Contract:* nothing new; no event, no reason, no second system writer, no exception in the policy for events. `STATE_MACHINES.md` names the two changes and points to `restored_goals`. *Code:* the second function in `goal_writes.py`. *S06:* the reason of a goal comes from `restored_goals`, if its version fits (X-33). *S09:* one more act in the closed list of `governance_log`; a class for each column of `restored_goals`. *Tests:* one exception in "state = last event", none in "versions without a gap" | `goal_writes.py`; S06 (A1); S09 §9.1, §9.2; `STATE_MACHINES.md` | S10 G3, G5; the authors the pointers, with their next versions. **For S06, its words (X-33, X-36):** "A1 and A2: if `restored_goals` has a row of the kind `ended` or `paused` for the goal with the goal's present `row_version`, `reason` comes from this row and not from the event: `restored` is shown as 'Paused by a restore', `erased_before_restore` as 'Ended: erased before the restore'. If the version differs, the row does not count; a row `way_back` never does. A window that was open before the restore is emptied when its session ends; one test shows it." **Exception to S03's OD-5** ("a person decides about pause, resume and cancel; the system never cancels a goal"): a decision of the orchestrator, **open to the owner's objection at the gate, not settled** |
| **E25** | **Two rules for every stage.** (1) A command that changes a goal checks the state as well as the version. (2) What shows the state of a goal reads `goals.status`, and `restored_goals` for the reason, never the last event | Every stage that brings a command or a screen; a plan approval above all | Its author; the tests of S10 G5 look for it |
| E11 | All new tables of 0012 get a class in the erasure catalogue, and **every table of every stage the column "in the outside list or not"** (§5.2) | S09 §9.2 | S10 G3 |
| E12 | The public name for the check of `Origin` is a fixed value of the release; still no setting for another host | S06, `revenueos-web` | Me |
| E13 | Three constants in each migration (§7.3) | S05 §8, work package B3 | Author of S05, if agreed |
| E14 | `lock-rights` runs again after each restore | Nothing in S04; only the runbook of S10 | S10 G4 |
| E15 | Warning and end date for copies; **the restore command itself, which deletes first and checks later (J-12)** | `S04_LOCAL_UPGRADE.md`, "Going back"; text of the warning in `RUNBOOK_S04_GOING_BACK_WARNING.md` | **The builder of S04, now.** S10 changes nothing there. The sentence "the restore command itself stays as it is" in my text is out of date |
| E16 | D1 waits without a fresh `journal_head`; what it never holds up (§5.1) | S07 §4.3 D1, §6 rule 11; `lock_goal_for_effect` of S04 | Author of S07 the text; S10 G5 the code |
| E20 | **New: every refusal means no; `stop_engaged` and `journal_stale`; what a deadline passes over** (§5.1). Must be in before S07's stops are built | `Gateway`, `_effect`, `NotAllowedReason` of S04; S07 §6 rule 11, §8 | **The builder of S04 the code, at the start of S05 (SR-156);** author of S07 the text |
| **E21** | **New: the note and the check before opening (§5.3, SR-158) in the local restore too, before any real data** | S04's scripts that make and put back `before-*.dump` | The builder of S04; not now, accepted for invented data |
| E22 | **New: the relay's count from the database, before a second relay runs** (§11.2, SR-160) | `relay.py`, `queue.py`, a migration, a right for the relay | Later, whoever brings the second relay; **the owner for the right** |
| E17 | App, agent, sender and monitor may read `journal_head` | Rights of S04 and S07 | Owner's review; S10 G3 |
| E18 | The migration login writes rows of the restore only while `restore_steps` has an open step (§6.2). **New, two exceptions:** ending the row of a tenant **(as `fetched` only in its step, §6.3)**, and rows with the source `provider` in `recovered_touches` (§6.3). **A third: ending the row of a customer in `restore_unknown_meetings` (in R8 the restore ends older rows itself, X-60). **A fourth: when the restore is over, a late request with its row in `governance_log`, and from a found file whatever only refuses (§6.3: opt-outs, suppressions, holds, ends of permissions, stops, suspensions, withdrawn keys, ends of roles and persons, and a hold of the sign-in where I2 refuses) with its notes in `journal_entries` (X-68, F10-9). A fifth: ending a row in `sign_in_holds`.** Every trigger that asks for this and that a program fires too looks at `session_user` first (§20.2). S07 has the sentence since its v0.2.12** | Triggers of S07, S08, S09 | Their authors the text; S10 G5 the code |
| E19 | `list_booked(from, to)`; `needs_person` for meetings asked for; reading open and counted meetings anew. **In S08 v0.10:** no event and no new version for `needs_person` (X-30); the open fact, one more row for the monitor and its right (X-34); two kinds of closure (X-38); the way for a hold without its reply (X-39) | S08 §1, §5.1, §5.2, §6.4, §8.3, §8.4 | Me; **the owner for the right of the monitor, with Q-266** |
| **E26** | **No real source, no connector, no model provider and no identity provider before N10-114 and N10-115 are green** (§11.5). Mail and calendar: Q-344, open; no real provider of theirs before it is answered and built; the call to a real identity provider in a program of its own [ORC] | S05 (Q-214, S05-SEC-09); S04 (D-62: the record is frozen, so only a dated section or the next ruling); S07 E5; S08 §8.1, D6; S09 §5.3 | The authors the pointer; S10 G1, G2, G7 |

### 20.2 Every trigger of S07 to S10, for each login that fires it

*Why:* a trigger normally runs with the rights of the login that writes. If that login may not read what the trigger asks, **the normal act fails,** not only the wrong one. This trap has come up four times (release of a tenant stop, X-24, X-37, X-40). So I went through all triggers of the drafts from S05 on, **by reading; nothing was run:** S07 v0.2.12 with its decisions, S08, S09 and this design. **The triggers, policies and functions of S05, and the policies of S04, stand in S05 itself: v0.4.12, §8.7 (reviewed, `REVIEW_S10.md` §22). So there is one list for each stage and not two;** the same form, the same rule. The code of S04 has none (C).

*How to read it.* "Login" = the function runs with the rights of the login that writes. "Owner" = with the rights of the owner of the tables, as the functions of S05 §8.6: fixed `search_path`, nobody gets the right to run it, it stands in the list of functions with its hash, it knows its caller by `session_user` and sees only the tenant that is set. r = reads, l = locks, c = calls. Foreign keys need no right of the login. The last column is one statement that must **pass**: one that is refused proves nothing, because a missing right refuses too.

| Trigger | Fired by | r, l, c | As | Right | Must pass |
|---|---|---|---|---|---|
| **S07 row in `goal_locks`** | **app** | Writes `goal_locks` | **Owner** (S07 v0.2.12, X-47) | Yes | A new goal |
| S07 row in `connector_locks` | Operator, seed | Writes `connector_locks` | Owner, as above | Yes | A new connector |
| S07 D1 | sender | r goal, tenant, tables of S07, `outbox_events.quarantined_at`, stops; from S09 roles and ends; from S10 `journal_head`, `recovered_touches`; l `goal_locks` | Login | Yes (S07 decisions 4.1 to 4.3a; S09 §4.2) | One send |
| **S07 D1.9 with the exception of S08** | **sender** | r which goal and contact the reply belongs to | Login | **No: X-48,** now named | An offer after a reply; only with the owner's sentence |
| S07 D2 | approver | r goal, action, holds, suppressions, confirmation; l action, gates | Login | Yes | An approval |
| **the same from S09 on (I1)** | **approver** | r roles and ends | Login | **No: X-46,** now named | The same |
| S07 D3 | app | r `contacts` | Login | Yes | A draft |
| S07 D4 | app; approver; sender | r `action_steps`, the proofs | Login | Yes, each | One step each |
| S07 D4 | inbound | The same | Login | Yes (S08 §5.2) | `blocked` after a reply |
| S07 D5 opt-out | approver; ingress | Only `session_user` | Login | Yes. **From 0012 on: mine 1** | One opt-out each |
| S07 D5 hold | ingress | The same | Login | The same | A reply |
| S07 D5 end of a permission | import | The same | Login | The same | One end |
| S07 D5 withdrawal | approver | The same | Login | The same | One withdrawal |
| S07 D5 stop pressed | approver; ingress; operator | The same | Login | The same | One stop each |
| S07 D5 `stop_releases` and release | approver | r confirmation, stops, tenant; reason `restored`: `database_epochs`, `platform_stop_events` | Login | Yes | A release; one with `restored` after R12 |
| S07 D5 platform stop | Operator | r its own table; from 0012 `restore_steps` | Login | Yes, owner of the tables. *The row rules bind the owner too, so it needs a policy that shows it these rows* (U) | Press and release |
| S07 D6 | app | r every act, S09's ends; l lock tables | Login | Yes | One settlement of each kind |
| **S08 `no` and `next`** | **approver** | r `webhook_inbox.processed_at`, earlier answers. **Not whether an earlier `next` ended without effect: the app checks that (S08 §5.1)** | Login | **No: X-45,** now named | "No", then `offer_times`; **a second `next`** |
| **S08 closure of a meeting** | **approver** | l `meetings`; r `counted_meetings`; from S09b the order and its approval | **Owner,** new | **No: X-45.** Now without any right for the login | "Not counted"; one with `erasure` |
| **S08 count of a meeting** | **inbound** | l `meetings`; r `meeting_closures` | Login | Lock yes. **Reading no: X-45,** now named | One count |
| **S08 claim for a read fact** | **inbound** | r `meeting_check_claims` | Login | **No: X-40,** now named | One check |
| the same | Restore (R8) | r `restore_steps` | Login | Yes | One fact in R8 |
| S09 `contact_erased` | app | r `contacts` | Login | Yes | A draft |
| **S09 I1,** each act of its §6.1 | **approver** | r confirmation, session, roles and ends | Login | First two yes. **Roles and ends no: X-46,** now named | One of each act |
| S09 I1, resume | app | The same | Login | Yes | One resume |
| **S09 "resume" needs its row** | **app** | r `goal_resumes` | Login | **Only INSERT was named: mine 2,** now named | The same |
| **S09 I2** | **approver** | l `role_end_locks`; r users, roles, ends, state of the connection | Login | Lock and users yes. **The rest no: X-46,** now named | One supervisor of two ends |
| S09 I2, first supervisor | Operator | The same | Login | Yes | The operator command |
| **S09 `effective_from`** | **approver** | r `retention_rules` | Login | **No: X-46,** now named | A second rule |
| **S09 I3, `retention`** | **app** | r `retention_rules`, goal | Login | **Rules no: X-46,** now named | An order by period |
| **S09 I3, `request`** | **approver** | r `privacy_decisions`, `user_ends` | Login | **No: X-46,** now named | An order after a decision |
| **S09 `waits_from`** | **approver** | r `meetings`, `calendar_facts` (highest number; **among equals as S08 §8.3, X-62**), `meeting_offer_slots` | **Owner,** new (X-51) | **`meetings` has no start: X-51.** Now without any right for the login | An order that waits: for a booked meeting that was moved, for one only asked for |
| the same | app | The same | Owner | Yes | The same by period |
| **S09 `created_at` of a confirmation** (X-53) | **identity** | Nothing: it only sets the clock | Login | Yes | One step-up |
| **S09 row in `role_end_locks`, from S09b in `seal_locks`** (X-53) | Operator, seed | Writes these tables | Owner, as S05's `tenant_locks` | Yes | A new tenant, then the end of a role |
| S10 `goals`, columns of the state | app | Only `session_user` | Login | Yes, by the form of §6.6 | Pause, resume |
| the same | Restore | c helper; r `restore_steps`, epochs, `restored_goals` | Login | Yes, only this login may call it | R6, R7 |
| **The kinds of rows of a restore, one line each (X-53):** opt-out, suppression | Restore, R5; **late, from a found file (X-68)** | r `restore_steps`; **late: epochs, `platform_stop_events` (is the restore over?)** | Login | See below the table | One from the list; **one late** |
| hold, with provider and event ID | Restore, R5; **late** | **The same two.** *Whether the reply has a hold of its own or an answer to `opt_out` is looked up by the command, not by the trigger* | Login | The same | One from the list; **one late** |
| end of a permission | Restore, R5; **late** | **The same two** | Login | The same | One from the list; **one late** |
| stop of the platform, a tenant or a connector, `restored` | Restore, R5; **late (F10-9)** | r `restore_steps`; **late: epochs, `platform_stop_events`** | Login | The same | One of each; **one late** |
| end of a role or a person (I1, I2) | Restore, R5; **late (F10-9)** | r `restore_steps`, roles, ends, state of the connection; **late: epochs, `platform_stop_events`;** l `role_end_locks`; **no confirmation** | Login | The same | One of two supervisors; **one late** |
| order `restored` with its items and its stored start (I3, `waits_from`) | Restore, R5 | r `restore_steps`; **the start comes from the list, nothing of S08 is read** | Login; `waits_from`: owner | The same | One of each scope, one that waits |
| closure from the list | Restore, R5 | l `meetings`; r `counted_meetings`, `restore_steps`, `journal_entries` | Owner | The same | One of each reason |
| closure, new | Restore, R6 | The same; r orders, items, the row `agreed` | Owner | The same | One marked meeting |
| `restored_goals`, and its second look at the commit | Restore, R6 and R7 | r `restore_steps`, epochs, `goals`; for `ended` orders, items, the row `agreed` | Login | The same | One of each kind |
| withdrawal of an approval | Restore, R7 | r `restore_steps` | Login | The same | One |
| action to `requires_human` (D4) | Restore, R7 | r `restore_steps`, `action_steps` | Login | The same | One from each open state |
| `recovered_touches` | Restore, R7, R8 **and R11 (X-73)**; later the late list and the end of a tenant's row | r `restore_steps`; not for the two exceptions of E18, **except an end as `fetched`: `restore_steps`, `provider_fetches`, `webhook_connectors`, `journal_files`; an end as `owner_decision`: `governance_log`** | Login | The same | One of each source; one end **of each kind; `gap_to` filled by `way_in_open`, and by the insert after it** |
| `restore_unknown_meetings` | Restore, R8; later its end | r `restore_steps`; not for the end | Login | The same | One row; its end; **one that takes over an older one (X-60)** |
| `provider_fetches` | Restore, R11; **late** | r `restore_steps`, epochs; sets the time **and the oldest T (X-58); late: `platform_stop_events`, `recovered_touches` (its cause and gap, not whether it is open: X-72), `governance_log` (F10-12)** | Login | The same | One request; **its `finished_at` and `complete`; one of the kind `late` for an open row, one for an ended row** |
| `restore_steps` | Restore | r its own table, **epochs, `platform_stop_events` (which earlier restore had ended)** | Login | The same | **The first row, also after a restore that had not ended;** open a step, `agreed`, `way_in_open` **(it also fills `gap_to` in `recovered_touches`)**, the next step |
| S10 reference to our request in `webhook_inbox` | ingress, webhook | Nothing: it ends at "no reference" | Login | Yes | **A normal webhook** |
| the same | ingress, fetching | c one function: open for this request, provider **and time,** yes or no; it reads requests, epochs, platform stop | Login; the function: owner | Yes, named in S08 §5.2; **its policies: §20.3** | A message in R11 |
| S10 `tenant_status_changes` | Operator | Nothing else | Login | Yes | A suspension |
| S10 clock in `journal_head` | auditor | Nothing else | Login | Yes | One round |
| **S10 `journal_files`, the step to `written`** | auditor; Restore, R5 | Nothing else: old and new row | Login | Yes | One file |
| **S10 `sign_in_holds`** | Restore, R5; **late;** operator, its end | r `restore_steps`; **late: epochs, `platform_stop_events`;** not for the end | Login | The same | One hold; its end |
| **S10 look on `sessions` and `step_up_confirmations`** | identity | c one function: is this person held, yes or no; it reads `sign_in_holds` | Login; **the function: owner (F10-13); only the trigger calls it (D1)** | Yes, without a right on the table. *The right to read of S09 §4.2 stays: the program itself needs it for the page* | A sign-in, a step-up |

**For the rows of a restore the login is the owner of the tables. It has every right, and still sees nothing without a policy** (FORCE row security). So the command sets the tenant for each transaction, and the tables without a tenant need the policies of §20.3. N10-112 stores one row of *each* line, not one for all.

**Compared with the reviewer's own list** (`REVIEW_S10.md` §20): the two agree on what fits, and on X-45, X-46 and X-47. X-48 was not in mine. Two points are only in mine:

1. **What 0012 adds to triggers that programs fire too** (opt-outs, holds, ends, withdrawals, stops, states of actions, closures, ends of roles): `session_user` first, in a statement of its own or as a `WHEN`; only for the migration login the look at `restore_steps`. **Otherwise every opt-out would fail from 0012 on.** Until now §6.6 said it only for goals, and §6.2 for closures.
2. The app login had only INSERT on `goal_resumes`.

**The rule for every later stage:** who writes a trigger adds one line here for each login that fires it. New rights to read are named columns only and stand in the owner's list (Q-266, Q-293, Q-332). N10-112 holds the table against the database. **The same for a policy that names another table and for a function with the owner's rights: a line in §20.3, the function with a case for "yes" and one for "no".**

### 20.3 Policies that read another table, and functions with the owner's rights (X-53)

*Why:* a missing right gives an error, and somebody notices. **A missing policy gives no row and no error.** A function that asks such a table then says "no" for ever, and every test that expects a refusal is green. That is the worst form of this trap. By reading only, nothing was run.

**1. Policies that name another table.** **The rule, in the corrected wording** (X-54, `REVIEW_S10.md` §22; the older one in its §16.4 said too much): *a policy names no **other** table, and no column of one, that a login may not read, if this login has any right on the policy's own table.* The columns of its own row need no right. A policy that reads its own table again in a sub-select does need it; there is none, and one that comes gets a line of its own here.

| Policy on | Login | Names | Right | Must pass |
|---|---|---|---|---|
| Those of S04 and S05 | | | | **S05 §8.7, lines 4 to 7** |
| S09 `sessions`, the second way (H-03) | identity | `sign_in_attempts`: only the row that the cookie names | Yes, and it needs the policy there that shows this row to this login | The callback of a step-up |

The policies for events (S07, S08), the lookups by one value (connector, code, cookie), those of `sign_in_attempts` for the clean-up, and those of the monitor name no other table.

**2. Tables without a tenant.** The usual tenant policy does not exist there. So each has policies of its own for reading, inserting and changing (X-57; *proposal,* U). **A command without its policy gives no error for reading and for `UPDATE`: it finds no row. `SELECT … FOR UPDATE` is held to the policy for `UPDATE` too.**

| Table | SELECT | INSERT | UPDATE |
|---|---|---|---|
| `restore_steps` | Owner | Owner | Nobody |
| `database_epochs` | Owner; every login of a program (§5.1) | Owner | Nobody |
| `platform_stop_events` (S07) | Owner, app, approver, sender, agent, monitor, **auditor (X-64)** | Owner (S07 §4.3, since its v0.2.13) | Nobody |
| `journal_head` | Owner, auditor, app, agent, sender, monitor (E17) | Owner: with every new epoch | **Auditor:** `file_no`, `sha256`, `seen_at`, `gone_back_at`, **and for the lock of the round** |
| `journal_files` | Owner, auditor | Auditor: `announced`. Owner: the last file as known (R10) | **Auditor and owner:** `announced` to `written`; the owner in R5 |
| `journal_entries` | Owner, auditor | Auditor; owner in R5 **and late (X-68)** | Nobody |
| `schema_compat` | Owner; every login of a program (§7.2) | Owner, in a migration | Nobody |

- **`DELETE`: nobody,** in none of these tables, and no policy for it.
- **The auditor reads every table from which the outside list is made (§5.2).** Without its policy the round finds nothing there and says nothing: a stop or an opt-out would never get into the list. N10-116 (f) takes the policies away one after the other.
- "Owner" is the role that owns the tables, so the migration login. It needs its policies for the steps of a restore and for its triggers; the owner's functions need them for their look. No login of a program is a member of it (S09 §4.2).
- The policies for reading show all rows: they name no person's data except who acted. The rights of a login must fit beside each entry; a policy alone gives nothing.
- S07's `platform_lock` has no tenant either; its policy for the lock stands in S07.

**3. Functions with the owner's rights.** "Tenant policy" = the usual one, for the tenant that is set; it covers the owner role.

| Function | What lets it see its rows | Must say yes, or do it | Must say no, or refuse |
|---|---|---|---|
| The three of S05 | S05 §8.6 and §8.7, lines 1 to 3 | There (N5-90) | There (N5-76, N5-79, N5-90) |
| S07 row in `goal_locks`, `connector_locks` | Tenant policy | A new goal, a new connector | No tenant set: refused |
| S08 `purge_webhook_data` | Tenant policy; it sets the tenant itself | One due body: 1 | Nothing due: 0; unknown tenant: an error |
| S08 closure of a meeting | Tenant policy; in a restore also no. 2 | "Not counted" for an open one | A counted one: refused, **because it sees the count** |
| S09 row in `role_end_locks`, `seal_locks` | Tenant policy | A new tenant has both | No tenant set: refused |
| S09 `waits_from` | Tenant policy | The start of the newest fact; the start of the slot | A meeting without either, or of another tenant: refused, never an empty start |
| S09 `purge_goal`, `purge_contact_in_goal`, `purge_contacts`, `purge_user_name` | Tenant policy; they set the tenant themselves. From 0012 on also no. 2 | One approved order each, and its number | An order that is not approved; content that is not named: `order_incomplete`, **because it sees it** |
| S09 `purge_attempts()` | Three policies of its own (S09 §4.2) | Two old attempts of two tenants: 2 | Only new ones: 0 |
| **S10 "is fetching open?"** | `provider_fetches`: tenant policy. `database_epochs`, `platform_stop_events`: no. 2 | In R11, own request, right provider, time in the bounds: yes. **After R12 with a request of the kind `late`, time in the gap: only `set_aside`; whether its row is open is not asked (X-72)** | After R12 **with a request from R11;** another provider or tenant; time outside: no |
| **S10 number of open meetings** | Tenant policy; `database_epochs`: no. 2 | One known, two unknown: 3 | No restore ever: 0 and no sentence; another tenant's meetings: not in it |
| **S10 "is this sign-in held?"** (F10-13) | Tenant policy; it sets the tenant itself, to that of the new row, and the setting of the caller is back when it ends (U) | An open hold: held, **also with an empty or a foreign setting of the caller** | No hold, or an ended one: free; no tenant or no person in the new row: an error. **A direct call by any login: refused** (D1) |

- **Where a row must always be there, "none seen" is an error, not a "no"** (*mine*): **the row of the newest epoch in `journal_head` for the lock of the round (§5.1, X-57);** a row in `database_epochs` and in `platform_stop_events` for the two functions of S10, because no program starts without the first and the migration of S07 writes one of the second. So a lost policy is noticed at the first call and not after weeks.
- The helper of the trigger on `goals` (§6.6) runs with the rights of the migration login. It needs no. 2 in the same way; its "yes" is R6 and R7 in N10-104 and N10-105.
- **A planted fault must be able to show itself** (X-55). Where the owner role itself fires the trigger (`connector_locks`, `role_end_locks`, `seal_locks`, every row of a restore), leaving out the owner's rights changes nothing: the statement passes. There the *policy* is taken away, and the rights with which a function runs are read from the catalogue.
- S05 and S07 test their functions when they build them (N5-90, N7-118), S08 and S09 too (N8-76, N8-88, N9-97, N9-98, N9-115). N10-113 runs all of them once more, because 0012 changes some and adds the tables without a tenant.

## 21. Remaining risks

| Risk | What stands against it | Rest |
|---|---|---|
| A rehearsal is taken for a recovery | Words in the record, N10-67 | People repeat good news |
| Up to about 15 s of opt-outs from our own screen lost if everything fails at once | The owner is told each time | **Open: Q-342** |
| Outside storage away: nothing is sent and no model is asked after 60 s | Opt-outs and stops go on; call after 60 s | A new way to stand still, on purpose |
| A taken-over journal program writes lies into the list | Signature and second place do not help against it; a person agrees before anything is erased | Invented opt-outs and stops would be applied. That is the safe side. **What looks invented is marked and shown before R12 (F10-6)** |
| The journal program hangs and keeps the lock of the round | The lock ends with its session; after 60 s everything waits and somebody is called | A stand-still, not a wrong send |
| After a restore a person must resume each goal | A list with all of them | Work; Q-333 |
| Managed database lets `lock-rights` pass with a warning, and its main login can become any login of ours | First hour of the account; comparison after each step | May overturn the choice of the service (Q-328) |
| One person holds account, restore, release and phone | B9 | Until then every "second person" is a text |
| Whoever controls the account controls everything, also the second one, if both have the same owner | Hardware key, alarm at sign-in | Open |
| The database was already bad when the copy was made | The note cannot show it. R3 compares rows and markers; the outside list | Open; no check of ours finds everything |
| The place kept apart is lost, and all notes with it | `backup_old` calls; a new copy with a new note at once | Until then there is no usable backup |
| The first real restore happens under stress | Commands instead of memory; monthly drill | Open |
| **A second restore before the first one ended, and the record outside is lost** | The oldest T also stands in the database from R4 on | Only a copy from before R4 shows nothing (§6.3) |
| **A customer stays closed for sends without an end, because nobody decides** | R11 shows it to the owner with range and reason; the screen of the customer says it | The price of "time heals nothing" (§6.3). Open to the owner's objection |
| **The oldest T in the record outside is too early, by mistake or on purpose** | R11 shows it and where it comes from | The database cannot refuse it; older messages would count as in time |
| **A found file is stored late, and orders for erasing in it are forgotten** | The command names each one (§6.3, N10-119) | A person must do them |
| **A found file holds an invented end or stop** (F10-9) | Signature with the key of its epoch; it can only refuse; each act is named in the record outside | It hits people who are working at that moment. A supervisor gives the role anew, a person releases the stop |
| **The network of a cloud is closed only on paper** | N10-114 again in S10b, before anything real | Open until then |
| Outside list as a new collection of personal data | Hashes and IDs only | Q-325 |
| Migration 0012 touches triggers of S07 and the chain of S09 | Table §20.1, agreed with their authors before code | The text is agreed; nothing is tried |
| A customer whose only supervisor has left stays stopped | Q-317, for the owner | Open until decided |
| The migration login owns the tables: a person who has it can switch the trigger on `goals` off and on again between the two comparisons | Two comparisons; no program has this login; B9; **the log of this login (F10-5)** | Seen only afterwards, and only if the log is out of its reach (§6.6). A login only for the restore would close it |
| The last event of a restored goal names an old state | `goals.status` and `restored_goals` are read; E25 | A later stage that shows the last event would be wrong |
| A meeting that was counted in the gap and belonged to somebody erased can never be counted | R6 shows it, a person agrees | Perhaps a number that a customer pays for |
| **A meeting whose booking started in the gap can never be counted,** although it takes place: its start is gone, and with it the proof | R8 finds it and shows it to a person | The customer sees too low a number. The safe side |
| A hold whose reply is gone can only become an opt-out; a hold on a domain stays | Fetching in R11 brings most replies back | One person or a whole company is not written to any more. Named to the owner |

## 22. Not checked

- **Tried by the reviewer, on plain PostgreSQL 17.12** (`s10/revprobe/`): the three facts after five ways back; that the last file is unknown in all five; the mark, as one table and one trigger; the entry that lies across T; the numbers that start again; the operator steps without a superuser; N on a newer schema. For v0.2: announcing before writing, with kills and copies; two journal programs with and without a lock; the exact bytes in the announcement; what the present gateway makes of a new reason.
- **Tried by nobody:** a power cut; the mark written on the connection that holds the lock; the new beginning after "lost for good"; ending the row of a tenant; signatures and second place; applying the whole list by ID with the migration login and its triggers; **everything of E23 and E24: the steps, the agreement by hash, the left-over orders, "the restore is over", the triggers on `goals` and `restored_goals`, the second comparison; that the monitor settles the money of an emptied goal; open facts and the worker that finishes them; the fetching by the ingress; **the oldest T after a second restore; when a row of a tenant ends, by its cause and its gap; the late run; the list of keys; the held sign-in; the log of the migration login; the policies for writing and the auditor's for reading (§20.3); a network without a way out, and what each program loads (§11.5: read in the code and the designs, not run; how container networks and the rules of a cloud behave is general knowledge);** both kinds of closure; that a goal paused by R7 works on. The places in the code were read, by me and by the design reviewer, not run;** the states of §6.3; pausing goals; the journal's 15 seconds; `journal_head` under load; the list of new rights from the release file; Temporal thrown away with the drafts S07 and S08; the entrance in the same task.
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
| **J-12** today's restore command | Not here: the builder of S04 | E15 |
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

## Appendix C: what changed from v0.3 to v0.4

| Source | Change | Where |
|---|---|---|
| **SR-158** (security reviewer, low) | S10 did not say it: R1 checked only the signatures of the outside list, and R3 looked at checksums after loading. Now a note for each copy, kept apart, and step R1a. Not only for dumps: a cluster copy and its write-ahead files too | §5.3, §6.1, N10-04, -87, -88 |
| Orchestrator | The note ends with its copy; a lost note makes the copy useless; the drill with an empty machine | §5.3, §13, K10-13, N10-89 |
| Orchestrator | Who holds the signing key: the owner's question, before real data | §3 B9, Q-323 |
| **V-07** (`REVIEW_S10.md` §8) | The alarm compares with `settled_at`; the line for stops names every kind | §12.2, N10-90 |
| **V-02** | Every login that S10 makes needs its own row in the event policy | §11.2, N10-91 |
| SR-156 | Number added; versions of the other texts | §20.1 |

**Nothing of this version was run.**

## Appendix D: what changed from v0.4 to v0.5 (`REVIEW_S10.md` §9, and SR-160)

| Source | Change | Where |
|---|---|---|
| **X-05** write-ahead files | A note for every stored file, also history and label files; PostgreSQL fetches only from the closed-off place | §5.3, §6.1 R1a, N10-87, -88 |
| X-06 no. 1 | Local tests sign with a test key | §5.3, N10-87 |
| X-06 no. 2 | R1 fixes the copy, R1a compares the note with it | §6.1, N10-87 |
| X-06 no. 3 and 4 | A write-ahead file goes with the last copy; a note left alone is cleared and not counted | §5.3, K10-13 |
| **SR-160** (security reviewer, medium; built in S05) | One relay until its count comes from the database; the alarm `relay_database_degraded` | §1, §11.2, §12.2, §20.1 E22, N10-69, -92, -93 |

**Nothing of this version was run.**

## Appendix E: what changed from v0.5 to v0.6

| Source | Change | Where |
|---|---|---|
| **S09 v0.9** (X-10): an order for one person in one goal | In the outside list, with goal, contact, hash and part; erased again in R6; the marks come back | §5.2, §6.1 R6, §6.2, E23, N10-94 |
| S09 v0.9: the wait for a meeting has an end | The stored start and the closure are in the list too | §5.2, §6.2, N10-94 |
| New versions | S08 v0.7, S09 v0.9, lock list v0.9 | §5.4, §20.1 |

**Nothing of this version was run.**

## Appendix F: what changed from v0.6 to v0.7

Sources: `REVIEW_S10.md` §14; the security reviewer's report of 2026-12-31, §5 and §8 (`s03review/REVIEW_20261231_B1p3_B2p2_B4_B5_S09_S10.md`), and their conditions for X-20 as the orchestrator passed them on.

| Finding | Answer | Where |
|---|---|---|
| **X-20** the cause `restored` was tied to the wrong time | Shortcut only in R5 and R6 before the epoch row; an order that is left over stays valid, with every normal check | §6.2, N10-94, N10-95 |
| Security reviewer: who opens and closes a step | The restore command; insert only; no right for a program | §6.2 |
| Security reviewer: agreement in place of "settled"; the cause is never an approval | Row `agreed` with name and hash, which the function computes itself | §6.2, N10-95 |
| Security reviewer: caller, orders, order of the steps | `session_user`; a trigger; R6 before R7 and R8 | §6.2, §6.1 |
| *Found by me:* two ways back where the epoch row fits | R2 stops and builds anew (decided by the orchestrator, the security reviewer agrees) | §6.1 R2, N10-97 |
| *Found by me:* the release of a tenant stop would have been refused for ever | It asks whether the restore is over; column `stop_no` | §6.1, §6.2, E3, N10-96 |
| *Found while writing:* a step left open by an earlier restore; "if it is not pressed" against "always" in R10; a goal that had not ended at T | `abandoned`; always; left over and named (**changed in v0.8**) | §6.1, §6.2 |

**Nothing of this version was run.**

## Appendix G: what changed from v0.7 to v0.8

| Source | Change | Where |
|---|---|---|
| Orchestrator, on my point in v0.7: a goal that had been erased must not come back | R6 ends it, then `purge_goal` | §6.1 R6, §6.2, K10-14, N10-98 |
| *Needed for it* | A new event with a reason of its own; one exception in the policy for events (**both gone in v0.9**); one more act in `governance_log` | E24 |
| *Found while writing:* the rows of the old order need not fit the older copy | The items are searched anew | §6.2, N10-99 |
| *Found while writing:* a part `meeting` that was done would wait again | Closed as "not counted" | §6.2, N10-99 |

**Nothing of this version was run.**

## Appendix H: what changed from v0.8 to v0.9

Sources: `REVIEW_S10.md` §15 and §16; the security reviewer's report, sections 9 to 11; the decisions of the orchestrator about both.

| Finding | Answer | Where |
|---|---|---|
| **X-24,** and the design reviewer's advice | The smaller form: the event `goal.ended_by_restore` of v0.8, its reason, the second system writer and the exception in the policy for events are gone. A row in `restored_goals` instead | §6.2, E24, G3, N10-98, N10-99 |
| ***Found by me in the code:*** R7 raised the version without an event, since v0.3 | The version stays in R6 and R7. **New for both reviewers** | §6.3, N10-100 to -102 |
| **X-30** the same trap for meetings | One rule for everything that has a version; R8 stores only facts, the meeting worker concludes in R11 | §6.1 R8 and R11, §6.2, §6.3, E19, N10-107 |
| **X-25** who writes `installed`; no row at all | The command of the first installation; two answers side by side | §5.1, N10-97 |
| **X-26** closures of meetings | Shown, in the list and in its hash; also for whole goals; a count can be lost | §6.2, N10-99 |
| **X-27** order | Search as the last act of R5; goals, person in a goal, contacts, names | §6.1, §6.2, N10-99 |
| **X-28** open model call at T | Counts as ended; third thing that the shortcut leaves out | §6.2, E23, N10-98 |
| **X-29** order approved, not carried out | A sentence in R11 | §6.1, N10-98 |
| **X-31** an old command can fit | Sessions end, and the state is checked | §6.3, E25, N10-103 |
| **X-32** the function | In `goal_writes.py`; way back and time; the version stays also when only the way back changes | §6.3, N10-102 |
| **X-33** the screen | `restored_goals` keeps the version, and its row wins | §6.3, E24, N10-76, N10-103 h |
| Security reviewer, 9.1 and 9.2, 10, 11 | Trigger on `goals`: `session_user` first, then the helper; two changes, each with its step, kind and row | §6.6, N10-104, N10-105 |
| Security reviewer, 9.2 "no general UPDATE" | Cannot be true for an owner; said openly, with a second comparison before R10 | §6.6, §21, N10-106 |
| Security reviewer, 9.5 | The exception to OD-5 stays open for the owner | §6.2, E24 |

**Nothing of this version was run.**

## Appendix I: what changed from v0.9 to v0.10

Sources: `REVIEW_S10.md` §17 and §18, and the decisions of the orchestrator about them.

| Finding | Answer | Where |
|---|---|---|
| **X-34** nobody wakes the meeting worker, nobody sees when it is done | The open fact, in the words of §18.4: a stored *fact* whose read has no claim. The monitor and R11 ask the same; the worker uses the stored read; what is erased does not count, suspended tenants are named | §6.1 R11, §6.3, E19, N10-107 |
| **X-35** things that need a first event | One sentence in the rule, and a table of all that the restore makes new. Messages come in R11 by the ingress | §6.1 R8 and R11, §6.2, §6.3, E5, N10-16 |
| **X-36** "paused" where nothing was paused | Third kind `way_back`, not shown | §6.3, §6.6, N10-76, N10-105 |
| **X-37** the form of the trigger | A statement of its own or a `WHEN`; no goal found refuses | §6.6, N10-104 |
| **X-38** two kinds of closure | Both, with their conditions; the list also carries `doubtful` | §5.2, §6.2, N10-108 |
| **X-39** the hold without its reply | A way of its own: only the opt-out. No lifting | §6.2, N10-109 |
| §18.5: the settlement of opt-outs from the gap | A condition of R11 | §6.1 R11, §6.2 |
| *Mine:* closures by the restore; `failed`; which epoch in `recovered_touches`; the sentence for S06 | As agreed; `recovered_touches` names the restore | §6.2, §6.3, E24 |
| ***Found while writing,* for both reviewers** | A booking that started in the gap can never be counted; fetched messages and the window of 300 seconds; the person of a closure who is unknown at T; "no" ends the restored hold too, if the event ID is the same; a hold on a domain | §6.2, §6.3, §21 |

**Nothing of this version was run.**

## Appendix J: what changed from v0.10 to v0.11

Sources: `REVIEW_S10.md` §19 and §20; the security reviewer's ruling on fetched messages, given by message; the decisions of the orchestrator about them.

| Finding | Answer | Where |
|---|---|---|
| **X-41** an order that waits for a meeting could never be carried out | The order names the meeting, with all that belongs to it. The sentence of R11 promises less | §6.1 R11, §6.2, N10-94; S09 §4.2 |
| **X-42** fetching could stop all sends of a customer | First the event ID, then the bounds; the hash is not compared | §6.3, N10-110; S08 §6.2, §7.5 |
| **X-43** who fetches | A program of its own; nobody else gets the provider's key for reading | §6.3, G5 |
| **X-44** place for the event ID; what the monitor reads | Two columns on the hold, provider too; S08 §5.2 | §5.2, §6.2 |
| **X-40, X-45 to X-48** triggers whose login may not read what they ask | One table, a line for each trigger and login, each with a statement that must pass | §20.2, N10-112; S08, S09 |
| Security reviewer, six conditions | All in. *Mine:* a fetched row outside the bounds also says that it was fetched, otherwise a later webhook would stop the connectors | §6.3, N10-110 |
| Orchestrator: a number that is too low must show it | A number for each customer, "at least" | §6.3, N10-111 |

**Nothing of this version was run.**

## Appendix K: what changed from v0.11 to v0.12

Sources: `REVIEW_S10.md` §21 and §22, and the decision of the orchestrator to take all of it as proposed.

| Finding | Answer | Where |
|---|---|---|
| **X-49** fetching could make a good webhook worthless | What is newer than our request is not stored; only its opt-out counts. The rest comes by webhook or with the next request. R11 ends with a last request that finds nothing new and older. **Waits for the word of the security reviewer, because it differs from their condition 3** | §6.1 R11, §6.3, N10-110 (j), (m); S08 §6.4 |
| X-49, small points | **Proposals for the security reviewer:** lower bound T minus 300 seconds; the row keeps the provider's time, and the database checks both bounds | §6.3, N10-110 (c), (l) |
| **X-50** the CHECK was too narrow | Without the reference only `set_aside`, with any reason | §6.3, N10-110 (k), (l) |
| **X-51** `meetings` has no start | `waits_from` in a function with the owner's rights | §20.2, §20.3; S09 §4.2 |
| **X-52** the number for the customer | Known by `operation_key`; closures; only the newest restore; words for 0 | §6.3, N10-111 |
| **X-53** missing lines | One line for each kind of row of a restore, for the clock of a confirmation, for the two lock tables; policies and owner's functions in §20.3, each function with a case for both answers | §20.2, §20.3, N10-112, N10-113 |
| **X-54** the rule for policies said too much | The corrected wording: only *other* tables, only logins with a right on the policy's own table | §20.3 |
| **X-55, X-56,** where they touch S10 | A planted fault that can show itself; a policy for writing too | §20.3, N10-112 |
| One list for each stage | The lines of S05 are gone here; its §8.7 has them | §20.2, §20.3 |
| *Mine* | A fetched message without an event ID gets the hash of its bytes as ID; a second restore asks from the beginning of the oldest open row; "no row seen" is an error where one must be there | §6.3, §20.3 |

**Nothing of this version was run.**

## Appendix L: what changed from v0.12 to v0.13

Sources: `REVIEW_S10.md` §23; the ruling of the security reviewer on the fetched messages, with two more planted cases; their condition "no route out"; the orders of the coordinator on all three.

| Finding | Answer | Where |
|---|---|---|
| **X-57** policies for writing were not complete | A table: table, login, reading, inserting, changing. No row at the lock of the round is an error with a call. *Mine:* every UPDATE there counts its rows; whoever writes an epoch writes the first row of `journal_head` | §5.1, §20.3 no. 2, N10-112, N10-116 |
| **X-58** a second restore could lose an opt-out from the first gap | Every question, and the lower bound for messages, starts from the oldest T. Until all of it is fetched, each tenant has `replies_unknown`. *Mine:* it also stands in the record outside; restores before the last one that ended do not count; the database takes the value from `restore_steps`, not from the command | §6.1 R1, R4, R8, R11; §6.2; §6.3; N10-117 |
| **X-59** | At least 300 seconds between the opening of the way in and the last request | §6.1 R11, §6.3, N10-118 (h) |
| **X-60** | The row keeps the beginning of its time; the older ones end in the transaction that takes them over | §6.3, N10-111 |
| **X-61, X-62** | In S08 v0.12 and S09 v0.14 | §20.2 |
| Small points of §23.3 | An event ID that has not our form gets the hash too; "still to be answered?" is asked by `reply_reviews` | §6.3, N10-118 (f) |
| **The security reviewer's yes, with conditions** | No longer proposals. The entry of an opt-out from a message that is not stored names fetched, request and event ID, held by a CHECK; the event ID does not count as seen; the time cannot be changed; `set_aside` sets nothing off; both limits are written | §6.3, N10-110, N10-118 |
| **No route out** (their condition, form agreed by the coordinator) | A list of addresses for each program; a program with an address outside loads neither package. Model calls already have a program of their own: a condition for the end of D-62. *Found while checking:* the designs of the sender, the inbound worker and the sign-in collide with it; three proposals | §8.1, §8.3, §11.5, E26, N10-114, N10-115 |

**Nothing of this version was run.**

## Appendix M: what changed from v0.13 to v0.14

Sources: `REVIEW_S10.md` §24; the decisions of the coordinator; first answers of the security reviewer on the fetched messages (before their review of this version). The changed lines, by number: `CHANGED_LINES_v0.14.txt` beside this file.

| Finding | Answer | Where |
|---|---|---|
| **X-63** "not reached R12" was asked for today | It is asked for the moment T, with the times in the record outside. *Mine:* 5 minutes for the two clocks | §6.1 R1, §6.3, N10-117 (c), (e) |
| **X-64** the auditor was missing at `platform_stop_events` | Added; `DELETE` is nobody's; the test takes the policy away for each table that the outside list is made from, one after the other | §20.3 no. 2, E6, N10-116 (f), Q-332 |
| **X-65** the common start check | The comparison of the vocabulary's hash only in the start of the activity worker | §11.5 no. 1 |
| **X-66** | In S08 v0.13 | – |
| **X-67** the collector is a way out | One sentence | §11.5 |
| **When a tenant's row ends** (coordinator, open to the owner's objection) | By its cause. Only `sends_unknown` ends by time; `replies_unknown` and `list_lost` end when the gap is closed or by one named decision of the owner with its range. The price and the limit are written. *Mine:* `ended_as`, and the step in which `fetched` can be true | §5.2, §6.1 R11, §6.3, §6.5, §21, E1, E18, N10-15, N10-82, N10-117 (f), Q-333 |
| **Security reviewer, oldest T** | The limit "too early cannot be refused"; R11 shows where it comes from; a case from before the lower bound | §6.3, §6.1 R11, §21, N10-117 (h) |
| **Security reviewer, origin** | Only the ingress writes `fetched`, held by the trigger; the look for the event ID reads only `webhook_inbox`; R11 lists entries without a request | §6.3, E5, N10-118 (i), (k) |
| **Security reviewer, `set_aside`** | By itself it ends no hold and changes no meeting; a case with a delivery report and a change in the calendar | §6.3, N10-118 (j) |
| **Security reviewer, no route out** | It is about code, not about data | §11.5 |
| **Q-344** mail and calendar | An open question with a recommendation and a fallback; no longer a proposal of mine | §11.5 no. 2, §20, E26 |
| Sign-in | Decided by the coordinator, open to the owner's objection | §11.5 no. 3, E26 |

**Nothing of this version was run.**

## Appendix N: what changed from v0.14 to v0.15

Sources: `REVIEW_S10.md` §25 (X-68 to X-70); the full reading of the security reviewer (section 19 of their report, F10-1 to F10-8, and their first view, section 15); the decisions of the coordinator on all of it. The changed lines, by number: `CHANGED_LINES_v0.15.txt` beside this file.

| Finding | Answer | Where |
|---|---|---|
| **X-68** what turns up after R12 had no way in | A late run and a found file: opt-outs count, nothing is released, counted or sent, no row ends. *Mine:* only messages from the gap; what else the file holds is named, orders for erasing above all | §6.3, E5, E18, §20.2, N10-119 |
| **X-69** an old gap could end as `fetched` | Each row keeps its own gap; a finished request to every provider for exactly this gap. *Mine:* `gap_to` is filled when the way in is opened; no provider at all is a refusal | §6.3, §20.2, N10-82 |
| **X-70** | In S08 v0.14. Shown by a run of the reviewer (§27 there) | – |
| **F10-1** which key checks which file | A list of keys by epoch, outside; a new one is entered in R4 and agreed by the owner by name | §5.2, §6.1 R1, R4, §7.5, §11.4, N10-11, N10-120 |
| **F10-2** the late run had no request | A request of the kind `late`, with bounds that the database holds; without a readable time not stored, but named | §6.3, §20.2, §20.3, N10-119 |
| **F10-3** a provider first connected in the gap | Its start is an entry that is never applied; only the owner's decision opens this customer | §5.2, §6.1 R8, §6.3, N10-121 |
| **F10-4** a person who was ended could sign in again | The sign-in is held until a person decides, and the screen says why. An operator can always end the hold, so nobody is locked out for good. Replacing stays Q-317 | §6.2, E9, N10-122; S09 v0.16 |
| **F10-5** switched off and on between the comparisons | The log of the migration login. *Mine:* no password may get into it | §6.1, §6.6, §21, N10-106 |
| **F10-6** invented entries | Marked in R5, shown in R11, applied all the same | §6.1, §6.2, §21, N10-123 |
| **F10-7** | In S08 v0.14 | – |
| **F10-8** | Roles in place of IDs | §5.1, §20.1, appendix A |
| **First view** of the security reviewer | "No" to a set-aside item; the row in `governance_log` with its hash; both clocks at each step; fields with a bounded form; the guard at the import; the trigger on `journal_files` | §5.1, §6.3, §11.5, §12.1, N10-114, -115, -117, -118, -124, -125 |
| **Q-328** | Their criterion is written down; the decision comes later | §5.4 |

**Nothing of this version was run.**

## Appendix O: what changed from v0.15 to v0.16

Sources: `REVIEW_S10.md` §29 (X-72 to X-75); the security reviewer's reading of the changed lines (section 20 of their report, F10-9 to F10-13). Both sets are accepted by the coordinator as proposed. The changed lines, by number: `CHANGED_LINES_v0.16.txt` beside this file.

| Finding | Answer | Where |
|---|---|---|
| **X-72** no late run for a customer whom the owner has opened | A late request needs a row with a filled gap, open or ended. It frees nothing. N10-119 is turned round | §6.3, §20.2, §20.3, E5, N10-119 |
| **X-73** a gap without an end | A row that is written after the opening gets `gap_to` at its insert | §6.3, §20.2, N10-82 |
| **X-74, F10-11** | In S08 v0.15 | – |
| **X-75** older than the gap | Like a newer one: not stored, searched, an opt-out counts, named | §6.3, N10-119 |
| **F10-9** a found file carried out only part of what refuses | What only refuses or protects at once; what destroys, releases, counts or sends only named; a later act of a person wins. [ORC], open to the owner's objection. *Mine:* the way of the normal act, because the programs are running; open sessions end; closures stay named, because they count | §6.3, §20.2, §21, E18, N10-119, Q-333 |
| **F10-10** the form of a password value | SCRAM-SHA-256 only, random, first into the store of secrets; the server is checked | §6.1 R4, §6.6, N10-106 |
| **F10-12** a late request without its record | A trigger refuses it | §6.3, §20.2, N10-119 |
| **F10-13** the look at the hold used the setting of the caller | A function with the owner's rights that sets the tenant itself. *Mine:* this form and not a refusal, because the answer is then right for everybody else too | §6.2, §20.2, §20.3, N10-122; S09 v0.17 |
| **Notes** of the security reviewer | One constant for the 300 seconds; the limit of the 5 minutes | §6.3, N10-123 |

**Nothing of this version was run.**

## Appendix P: what changed from v0.16 to v0.17

Sources: `REVIEW_S10.md` §30 (X-76, X-77); section 22 of the security reviewer's report (D1, D2). All low and accepted; no further reading was asked for.

| Finding | Answer | Where |
|---|---|---|
| **X-76** a sign-in at the same moment slips past a late hold | The look at each request asks for an open hold too | §6.2, N10-122; S09 v0.18 §5.4 |
| **X-77** | In S08 v0.16 | – |
| **D1** a direct call could ask about any tenant | Only the trigger may call the function | §6.2, §20.2, §20.3, N10-122 |
| **D2** two clocks were compared | "Later" is an act after the release in R12. *Mine:* an act in R11 does not count | §6.3, N10-119 |

**Nothing of this version was run by me.**

## Appendix Q: what changed from v0.17 to v0.18

Source: two questions of the author of S07 while writing S07 v0.2.14; ruled by the coordinator, open to the owner's objection.

| Question | Answer | Where |
|---|---|---|
| Does a late stop of the whole platform count too? | Yes, unless somebody pressed or released the platform stop after R12. *Mine:* the release in R12 itself is no later act, otherwise no late stop could ever count | §6.3, §20.2, N10-119 |
| A hold from a found file, whose reply a person has answered in R11 | Named and not carried out: the answer is the later act on the same object | §6.3, N10-119 |

S07 v0.2.14 also adds a second unique key to `stop_events`, for stops of a whole tenant, where the connector is empty. It fits; until now only the note in `journal_entries` kept a repeat from pressing such a stop twice.

**Nothing of this version was run by me.**

## Appendix R: what changed from v0.18 to v0.19

Source: `REVIEW_S10.md` §32; the coordinator's word on each, X-86 open to the owner's objection. No further reading was asked for.

| Finding | Answer | Where |
|---|---|---|
| **X-85** the release of a stop swallowed a suspension | For a suspension only its lifting after R12 is a later act | §6.3, N10-119 |
| **X-86** what is a later act for a stop | Nothing: every late stop counts. The same entry counts once. It replaces the two sentences of v0.18 on the platform and on the release in R12 | §6.3, E3, N10-119 |
| **X-87** a hold without its question; an answer at the same moment | The question is `opt_out`; if the reply is here with its own hold for the same address, the entry is only named | §6.3, §20.2, N10-119 |
| *Found while writing (C, in S07 v0.2.15):* no key for the platform | `platform_stop_events` needs column and key too | §6.3, E3 |

**Nothing of this version was run by me.**
