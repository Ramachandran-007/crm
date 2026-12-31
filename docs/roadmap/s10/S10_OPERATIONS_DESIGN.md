# Revenue OS: S10 design, operations and hosting (draft v0.1)

- **Date:** 2026-12-31. **Status:** draft, design only. No code, no cloud account, nothing provisioned, no paid service. Not reviewed.
- **Belongs to it:** `S10_DECISIONS.md` (Q-317 to Q-341). § numbers refer to this file unless another is named.
- **Rests on:** blueprint §3.3, §4, §11.6, §13, §16.2 (row S10), §16.5 (H6), §17, §21, OPEN-03, OPEN-04; `DEPLOYMENT_PROFILES.md`; `THREAT_MODEL.md` B12, B13; ADR-010; the roadmap files 02, 03, 05, 07, 08; the drafts S05 to S09.
- **Marks:** (C) read in the code or documents at `4007ba7`; (B) blueprint; (R) roadmap; (S4) to (S9) drafts; (U) untried, nobody has run it; (search) seen only as the summary of a web search, page not opened; (unchecked) from general knowledge. **I ran nothing for this design,** no database and no stack.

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

1. **A restore is treated as an accident that goes on.** The database comes back closed, not open. It opens step by step, and a person gives the last step (§6).
2. **A database knows whether it was restored,** and every program refuses to work with one that nobody released (§5.1).
3. **What takes away a right or protects a person is also written outside the database,** within seconds: opt-outs, stops, suspensions, ends of roles, erasures (§5.2). After a restore these are applied again. **What gives a right is never applied again;** a person must give it anew.
4. **Every approval from before the restore is void,** and everybody who may have been written to counts as written to (§6.3). Nothing is sent twice, at the price that some messages are never sent.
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
| Restore | One command in `S04_LOCAL_UPGRADE.md`, "Going back". Nothing notices afterwards that the database is old | §6 |
| **Programs on a newer database** | **They refuse.** `SUPPORTED_SCHEMA_REVISIONS = {"0005"}` makes the API "not ready"; relay, workers and monitor stop with `role differs from the catalog` | §7 |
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

A restored database looks exactly like the old one. A program that finds it at the usual address would simply go on, with the state of yesterday. So:

**Table `database_epochs`** (no tenant, insert only, only the migration login writes): `no`, `kind` (`installed`, `restored`, `moved`), three facts about the cluster, `by_name`, `reason`, `at`. **The newest row must fit to the cluster that answers.** The three facts, because each catches another way:

| Fact | Changes when |
|---|---|
| System identifier of the cluster | The data was loaded into a new cluster from a dump |
| Timeline | Recovery to a point in time has ended (unchecked for the managed database) |
| Number (OID) of the database | It was dropped and loaded again in the **same** cluster. That is exactly the local command in `S04_LOCAL_UPGRADE.md`, "Going back" |

**A fourth case changes none of them:** somebody starts an old copy of the whole disk. Against that every batch of the outside list (§5.2) carries the write position of the database (LSN). A database whose position is *behind* the last batch has gone back.

- Every program checks the three facts at its start **and at each new database connection,** because a restore can happen behind a running program. The code already compares two such facts for another purpose (`check_same_database`, C).
- No fit: refusal `database_not_released`, exit 3; the API answers 503. **Also the monitor starts nothing then;** otherwise it would start the workflow of every old goal at once.
- Only the journal program and the monitor read the outside list. If the position is behind, the journal program sets `gone_back`, and the monitor reports it. Programs that already run notice this case only then: a gap of up to one round (§5.2).

### 5.2 The outside list, "journal" (Q-332, Q-325)

**What goes in: everything that takes away a right or protects somebody.**

| Entry | From | Content |
|---|---|---|
| Opt-out, suppression, hold, end of a permission | S07, S08 | Tenant, hash of the address, kind |
| Stop pressed: tenant, connector, platform | S07 | Number, scope |
| Suspension of a tenant | S04 | Tenant |
| End of a role, of a person; connection closed | S09 | IDs |
| Webhook key or connector withdrawn | S08 | IDs |
| Request of a person taken in; erasure order and its rows | S09 | Order, table, row ID |
| Start of a send or booking | S07, S08 | Action, `operation_key`, hash of the address |
| Last hash of the record chain | S09 | Number, hash |

**What never goes in:** names, addresses, texts, and everything that *gives* a right: approvals, roles, releases of stops, permissions, longer periods for keeping data. Its loss is an annoyance; giving it back without a person would be a danger.

**How.** The command `revenueos-audit` of S09 already reads the record tables with its own login (`revenueos_auditor`) and writes the last hash into a file outside. S10 gives it a second, faster task: every 15 seconds (U) it writes what is new as one numbered file, with the hash of the file before it, the write position and the facts of §5.1. Then it notes the entries in `journal_entries (source, source_id)`. If it dies in between, an entry stands there twice; that does no harm, because each can be applied twice.

**No new login, but more reading rights** for the auditor role. They need the owner's review, as in S09 (Q-293).

**Honest limits.** (1) **The list is late by up to about 15 seconds.** An opt-out that was confirmed in these seconds is lost if the database is lost in the same moment. Not chosen: wait with the answer until the outside file is written. Then a fault of the outside storage would refuse opt-outs, and that is worse. (2) It holds hashes of addresses. They can be found by trying addresses (S9 §9.4), so the list is personal data: Q-325, lawyer. (3) On one computer it is a second folder. That proves the procedure, not the protection. Storage that nobody can overwrite is part (b), in the second account. (4) **The list must live longer than the oldest backup,** otherwise a restore cannot erase again.

The monitor reports `journal_late` from 60 seconds on.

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
- **Copies nobody thinks of.** `infra/local/.state/before-*.dump` on the owner's computer hold everything from before each upgrade, without an end date. The same is true of logs that a CI run stores. For real data both would bring erased people back. S10a gives such a copy an end date of 30 days in its name, `make upgrade-status` names the expired ones, **and only the owner deletes them.**

### 5.4 Rights on a database without a superuser (Q-328). **To be tried first**

Our rules on rights rest on steps that only a superuser can do:

| Step | What it does | Without a superuser |
|---|---|---|
| `lock-rights` (SR-153) | Takes 16 built-in functions for advisory locks away from everybody and gives two of them to two roles | In PostgreSQL only the owner of a function or a superuser may do this. **I expect a refusal on RDS** (unchecked: a search gave no answer) |
| Large objects | Takes the three functions away that write outside every table | The same |
| `CREATE ROLE`, attributes, limits | Our logins | Probably possible |
| Compare with the reviewed catalogue | Reads only | Possible |

**Why it matters:** SR-153 rests on "only app and owner may take an advisory lock". Without it, any of our programs that was taken over could hold back all effects and stops of a tenant.

1. **S10a, local (U):** run every operator step as a login that may make roles and databases but is no superuser. The list of the steps that fail is the result. This is a model of a managed database, **not a proof about RDS.**
2. **S10b, first hour of the account, before anything is built on it:** the same list on the real service.
3. If `lock-rights` fails there, the choices are: another managed service, a database that we run ourselves (more work, more risk), or accept it with a finding and an own limit on sessions. **The security reviewer decides, not the author** (Q-328).

**After every restore and every new version of PostgreSQL** the steps run again, in this order: roles, `lock-rights`, purge right (D-37), then the comparison. A physical copy brings the rights along; a dump brings no roles at all (search). In both cases the comparison decides, not what we expect. PostgreSQL is raised together with this step: the comparison names a function that a new version brings (S4 §24.1).

## 6. The restore

### 6.1 The steps (Q-331)

T = the moment to which we go back. "Gap" = the time between T and the moment when the old database stopped. One command, `revenueos-restore`, leads through the steps, writes down each with its time, and goes on where it stopped.

| Step | What | Goes on only if |
|---|---|---|
| R0 | **Stop the old world.** All programs down; the logins of the old database closed. If it cannot be reached: withdraw the keys at the provider, so that nobody can send with them | The old database accepts no login of ours, or a person signs that it cannot be reached and the keys are withdrawn |
| R1 | Choose T; write the start time and "restore begun" into the outside list | T lies within the backup |
| R2 | Restore into a **new**, closed-off place: no way to a provider, to Temporal or to the internet | The database answers; the epoch does not fit, so no program can start (§5.1) |
| R3 | **Check:** checksums; number of the migration; markers with known hashes; rows per tenant against the last sign of life; FORCE RLS and the A-07 checks; tenant numbers | All equal. This is also the check "the right data for the right customer" (threat model B13) |
| R4 | **Rights and passwords:** steps of §5.4; **new passwords for every login,** because an old backup brings back old ones, also one that was changed after a leak | Comparison without a difference |
| R5 | **Apply the outside list:** every entry after T, in order (§6.2) | Every entry has a result |
| R6 | **Erase again:** all orders of the list, then the daily clean-up for everything whose time is over | 0 rows open. Searched with the marked names of the drill |
| R7 | **End what is good only once** (§6.3): sessions, sign-ins, step-ups, approvals | 0 open |
| R8 | **Compare with the providers** (§6.3) | Every send in the gap is assigned, or its tenant stays closed for sends |
| R9 | Empty Temporal, new namespace (§6.4) | 0 workflows |
| R10 | **Press the platform stop** if it is not pressed, then write the new row in `database_epochs`. Only now can programs start | The stop is read back |
| R11 | Start the programs. Signing in, reading, pausing, opting out work. **No model call, no tool, no send** | The monitor has made a full round without a new finding that nobody has looked at |
| R12 | **A person releases the platform stop** with the operator command of S07, with name and reason | From B9 on: a second person agrees |

**Between R10 and R12 there is no new kind of state:** it is the platform stop of S07, which already keeps model calls, tools and sends back, and already needs a person. S07 takes a platform without any row as stopped; a restored one *has* rows, perhaps with a release that is too old. So R10 always writes a new stop.

**What the owner gets told,** always: from when to when data is lost, how many requests got the answer "accepted" and are gone (from the access logs, if they survived), which tenants stay closed and why.

### 6.2 Taken away again, not given again (Q-332)

| In the gap | After the restore |
|---|---|
| Somebody opted out | Suppressed again from the list, before any program starts |
| A stop was pressed | Pressed again, as a new stop with reason `restored` |
| A stop was **released** | Not repeated. The old stop is still there; a person releases it anew |
| A tenant was suspended | Suspended again. A lifted suspension is not repeated |
| A role or a person was ended | Ended again. **The end of the last supervisor is refused by I2;** then the entry goes to a person (§6.5) |
| A role was **given** | Lost. A supervisor gives it anew |
| A person asked for deletion | The request is there again. If the order had run: the rows are erased again |
| A period for keeping data was made shorter | Not repeated by itself; it is on the list for the security role |
| A webhook key or connector was withdrawn | Withdrawn again |
| An audit export was made | It holds rows that are gone now. The chain goes on **behind the last number of the outside list,** with an entry "restored, numbers … to … lost". So a number never stands for two different records, and the check of an old export stays true |

### 6.3 Nothing is sent twice (Q-333)

**The danger:** a mail that was approved at T and went out one minute later is, after the restore, approved and *not* sent. The database would allow it: its row in `action_dispatches` is gone.

| State at T | What happens |
|---|---|
| Waiting for approval | Ends. A new proposal is needed |
| **Approved, no send begun** | **The approval is void,** reason `restored`; the action ends as "requires a person". The provider is asked by `operation_key`. In every case the address counts as "perhaps written to" for 30 days |
| Send begun or "unknown" | The normal way of S07: ask, never send again |
| Ended | Stays |
| **Created and sent after T** | We know nothing about it. The start of the send stands in the outside list, if it is not younger than the last batch; the provider's list of the gap has the rest. Each hit writes a row "perhaps written to" |

- **New table `recovered_touches`** (tenant, hash of the address, kind, time, source `journal`, `provider` or `void_approval`, number of the restore). S07's rule D1.9 (nobody is written to twice within 30 days) must read it too: a change of a trigger of S07, by the migration of S10. The same table serves S08 for invitations.
- **"Again" is not offered** for such an action, as after "unknown" in S07.
- **Why `operation_key` alone is not enough.** It protects against the *same* action being sent twice, if the provider keeps to it. After a restore somebody would make a *new* action for the same person, with a new key.
- **If the list has a hole and the provider cannot give its list,** nobody knows whom we wrote to. Then this tenant stays closed for sends **for 30 days,** or until a person decides it in writing.
- **Replies that came in during the gap** are gone too, and the provider will not send them again because we had said "received". Among them may be opt-outs. So R8 also fetches the incoming messages of the gap; that is the function of Q-287 (S08). Without it: the same 30 days.
- **Sessions:** a new secret file for the server ends them all (S9 §5.2), and the rows get an end. Attempts of a sign-in and step-ups die with them, because a step-up needs a session that has not ended (I1).
- **Repeat keys of requests** (7 days, D-01, D-23): keys from the gap are gone, together with their goals. A client that repeats its request makes the goal then, once. That is right. Keys that had been deleted are back; the daily clean-up takes them.
- **Money.** Model calls of the gap were paid, but their cost is gone from our books. Today only the mock exists. For a real provider: the tenant's day and the month stay closed for calls until a person has entered the amount from the provider's bill. No path exists for that entry; it belongs to the stage that brings the first real provider (S04-SEC-20).

### 6.4 The outbox, the inbox and Temporal (Q-334)

- **Outbox and inbox come from the same moment T.** An event that was delivered after T is waiting again; its effect in the database is gone as well, and so is its receipt. It is delivered again and has its effect once. Nothing to repair.
- **Temporal is not from the moment T.** Its workflows know steps that the database does not, and goals that do not exist any more. **Repairing them one by one would be guessing.** So all are ended, and the monitor starts one for each open goal from PostgreSQL. `WORKFLOW_VERSIONING.md` §6 has this way ("last resort", tried with the present code, C), and S07 has the case "Temporal loses everything while an action is unknown" (K7-14). A new namespace instead of ending them one by one: then no late answer of an old worker can arrive.
- **For this to be true, nothing may stand only in Temporal.** A test ends all workflows at random moments and compares the results with a run without it. Every wait must be calculated from a time in the database. S03 to S08 say so; the test looks for the first exception.
- So **if only Temporal is lost,** the same steps count from R9 on, without a platform stop.

### 6.5 What this costs

- Approvals and roles of the gap must be given again. People who were waiting for a message do not get it for 30 days.
- If the only supervisor got the role in the gap, the tenant has none: that is the operator command of S09 (Q-317).
- **An old database can come back.** R0 closes its logins; if it could not be reached, it is destroyed as soon as it answers. Until then both worlds exist, and only the withdrawn keys keep the old one from sending.

## 7. Going back to the older release (Q-336)

### 7.1 Why it does not work today

Two locks, each right for itself (C): the API accepts exactly the schema numbers in its own list, and relay, workers and monitor compare every right with their own catalogue. Release N knows nothing of the migration of N+1. **So if N+1 has a migration, N does not start any more, and "roll back the image" ends in a standstill.** D-51 accepted this only "while everything runs locally". Taking the migration back is refused as soon as there are new data.

### 7.2 The rule

1. **Widen first, narrow later.** A release may add. What the release before it needs is taken away one release later at the earliest (R §4.5).
2. **The migration says so itself.** Table `schema_compat (revision, fits_since, extra_rights)`, written only by the migration: "0013 fits to every program from 0012 on; new are these tables, columns and rights".
3. **Release N accepts a newer schema only** if a line leads from there back to a number N knows, everything N needs is there exactly, and what is *more* than in its own catalogue is exactly the declared list. An undeclared right too many still stops it. So the check stays as strict as it is, it only learns to read one page more.
4. **A test proves the claim,** not the author: the whole suite of release N runs against the schema of N+1, with rows in it (S02-SEC-60).
5. **Read first, write later.** Release N must know a new kind of event before anybody writes it; otherwise the old relay puts it aside for good (S8 §5.3). So N+1 may *read* the new kind, and it *writes* it only after a switch that is set when going back is no longer planned. The switch is a setting of the release, not a row that a program can change.
6. **Workflows:** a change stands behind `workflow.patched`. If old code must meet newer histories: end all and start again from PostgreSQL (§6.4).
7. **One release at a time, and the way back ends** when the switch of rule 5 is set or a narrowing migration has run. From then on the way back is a restore, with everything in §6. The deployment command says this before it goes on.

The first release that has this rule cannot be taken back below itself.

### 7.3 A first step already in S05 (proposal)

The rule counts only for migrations that say what they are. A migration is frozen once it is merged, so each stage that says nothing is a gap that cannot be filled later. **The smallest step, for 0006 on:** two constants in the migration file.

```python
FITS_SINCE = "0006"   # oldest release whose whole suite was run against this schema; its own number = nobody has tried
NARROWS = ()          # what an older release needs and this migration takes away or makes stricter
```

- `check_migrations.py` refuses a migration from 0006 on without them. It does not judge whether they are true. **No program reads them,** no table, no change of a check at the start, nothing for the owner to do.
- `"0006"` is the safe value and is always allowed. So S05 has no extra test.
- One sentence for authors: a new kind of event gets its reader in one release and its writer in the same or a later one, and `NARROWS` names it as "new event" if it is the same.

S10 later fills `schema_compat` from these constants and adds the test. **It is not decided;** the author of S05 (work package B3) would write it. 0001 to 0005 stay as they are.

### 7.4 The drill

Under a steady load of invented goals, with a pause, an opt-out and a send in it: N runs → migration (adds a table, a column, a right and an event) → N+1 → new goals → back to N → N+1 again. Expected: no goal lost, no event put aside, no second send, no answer other than 503 with `Retry-After` in the change. Time measured per step. The migration and the event of the drill live in `tests/` and are **never** in the shipped chain.

### 7.5 One file per release

Digests of the images; the commit; the number of the schema and how far back it fits; the hash of the settings without secrets; the policy files; the list of parts; the results of the scans; who approved. `deploy`, `rollback` and `restore` take **only** such a file, never a loose version name.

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

**S10a (a):** the programs learn TLS and a credential per program; tested against a local server that demands both. A plain local server refuses nothing, so this row needs one with sign-in switched on. We also **count the actions per goal**, which gives the price later. And we decide how old `patched` branches and histories go (OD-12): when no open workflow is older and no release that needs them can come back, by the three steps of `WORKFLOW_VERSIONING.md` §4.

## 10. SLO, load and chaos

### 10.1 What may be said after which measurement

| Row of B §13.3 | On our computers | In staging | Only with real use |
|---|---|---|---|
| Goal accepted, 95 of 100 within 800 ms | A number with date and machine: "local measurement". Good for comparing two of our releases | **Baseline** | – |
| First sign of life in the chat within 2 s | The same | Baseline | – |
| Accepted goal is never lost; no action without right; suppression; tenants apart; workflows go on | **Can be proven here,** as far as tests can: they are about logic, not speed | Again, on the real services | – |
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
| Object storage gone | Outside list cannot be written | The real service |
| Secret changed | Yes (§11.4), under load | With the secret service |
| Recovery to a point in time | On a plain PostgreSQL (§6) | **On the managed one** |
| Old workflow histories | Yes | Yes |
| Release taken back | Processes and images (§7) | Deployment service, step by step |
| Wrong DNS or certificate | Certificate expired or for another name, for all our outgoing connections | Real names |
| Emergency rule of the web firewall | No | Yes |

Every case has a condition that must hold **during** the fault, not only after it: no accepted goal lost, no second send, no foreign tenant, stopping and opting out possible or clearly refused.

## 11. Programs, entrance, secrets

### 11.1 The profile `staging`

Today every program refuses it. That stays so in S10a. The code behind it can be written and tested, but **the word `staging` is accepted only by a build of S10b**, after B1. It then demands: a real identity provider and no synthetic key; TLS to database and Temporal; an epoch that fits; no fault switch; no fake provider except those named for staging; `data_kind = 'synthetic'` (S9).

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
| Record chain broken; database `gone_back`; epoch does not fit | Once | Call |
| Rights differ from the catalogue | Once | Call |
| Journal late; restorable time old | 60 s; 30 min in staging | Call; list |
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

### 12.3 Who watches the monitor (Q-316, Q-329)

**I did not find Q-316 in any file; I take the coordinator's words for it:** who watches the monitor is a question for the owner.

- After each **complete** round the monitor sends a sign of life outwards: a number, the time, "looked at everything" yes or no. A round that could not check something is no sign of life.
- The receiver stands **outside** what it watches. If nothing comes for 5 minutes, *it* calls the person. So it also notices when the whole computer or account is gone.
- Once a month a test alarm goes to the real phone, and a person must confirm it. An alarm nobody has ever heard is none.
- S10a: the receiver is a second small program in another container. **That proves the logic, not that somebody is woken.** For staging: a service outside the account, or at least in the second account, and B10.

The monitor's login stays as narrow as it is: IDs, states, times. It gets the ages of journal, epoch and gates, and no content.

## 13. Runbooks and drills

New: `DEPLOY.md`, `BACKUP_RESTORE.md`, `SECRET_COMPROMISE.md`, `STUCK_QUEUE.md`, `PROVIDER_OUTAGE.md`, `MONITOR_SILENT.md`. The others of B §21 come with their stages.

**"No runbook is considered valid until someone other than the author executes or tabletop-tests it"** (B §21). In S10a another agent runs them from the text alone, without questions to the author, and notes every place where it had to guess. That finds bad texts. **It does not replace a person** (B9), and the gate record says so.

## 14. Crash points

Each: kill at the point, start again, same command. The result must be the same as without the kill.

| No. | Killed | Expected |
|---|---|---|
| K10-1 | Journal: file written, not noted in the database | Entry twice, applied once |
| K10-2 | Journal: half a file | Not taken; written anew; the chain of files stays whole |
| K10-3 | Restore after R2, before R4 | Closed. Old passwords open nothing, because no program passes the epoch check |
| K10-4 | In the middle of R5 or R6 | Goes on; every entry has one result |
| K10-5 | R7, half the approvals void | The rest follows; none is used |
| K10-6 | Between the platform stop and the epoch row (R10) | Closed |
| K10-7 | Answer to the commit of the epoch row lost | "Unclear, please look". What is stored counts, and the stop is there in both cases |
| K10-8 | Migration of N+1 killed; container killed in the change between N and N+1 | Schema old or new, never between; the other copies go on |
| K10-9 | Password changed in the database, not yet stored, and the other way round | One of the two works; the command goes on or back; no program is shut out for good |
| K10-10 | A **second** disaster during the restore | Begin again at R1; the outside list still has everything |
| K10-11 | Collector, receiver or limiter dies | Work goes on; for the receiver: a call |

## 15. Negative cases (before code)

"Exit" = belongs to the exit row of the blueprint. "Where": L = logic that can be fully tested on our computers, S = only in staging, L+S = both, and both are needed. **No "yes" counts for the exit by a local run alone:** the exit row stays BLOCKED until the timed drills have run in staging. The test names are rows of §16.

**Restore**

| No. | Case | Expected | Test | Planted fault that must turn it red | Exit | Where |
|---|---|---|---|---|---|---|
| N10-01 | A program starts on a restored database: recovery to T; dump into a new cluster; dump into the same cluster; restored behind a running program | Refusal `database_not_released`; API 503; the monitor starts no workflow | SEC-01 | One of the three facts is left out of the check | yes | L+S |
| N10-02 | An old copy of the whole disk is started; none of the three facts changes | `gone_back` within one round of the journal, call | SEC-01 | The write position is not compared | yes | L+S |
| N10-03 | A program writes an epoch row, or a person skips a step of the restore | No right; the command refuses the later step | SEC-01 | The app role gets INSERT | no | L |
| N10-04 | Restore for the wrong time, from another environment, a backup with one file missing or changed | R3 refuses and names it | SEC-02 | The check looks only at the exit code of the restore | yes | L+S |
| N10-05 | The operator steps are left out after a restore; one right too many; `lock-rights` missing | R4 refuses; no program starts | SEC-03 | The comparison runs before the steps, not after | yes | L+S |
| N10-06 | A password that was changed after a leak, tried after a restore to a time before it | Opens nothing | SEC-03 | R4 keeps the old passwords | no | L+S |
| N10-07 | **A person was erased in the gap** | Marked name and address nowhere in the database, before a program starts | SEC-04 | One order is taken out of the list | yes | L+S |
| N10-08 | Somebody opted out, asked for deletion or was put on hold in the gap | Suppressed, asked, held again | SEC-04 | Entry applied only after the start of the programs | yes | L+S |
| N10-09 | Stop, suspension, end of a role or person, withdrawn key in the gap | All in force again | SEC-04 | One kind of entry is left out | yes | L |
| N10-10 | Release, role given, approval, permission in the gap | **Not** repeated; not in the outside list at all | SEC-04 | The list also writes releases | no | L |
| N10-11 | Outside list: hole, wrong hash, wrong order, foreign environment, missing | Restore stays closed and says which files | SEC-05 | The chain of files is not checked | yes | L+S |
| N10-12 | Outside storage away for 10 minutes | Opt-out still gets its answer; `journal_late` after 60 s; afterwards everything is there | SEC-05 | The entry is marked as written before the file is | no | L+S |
| N10-13 | **Approved at T, sent one minute later, restored, programs start** | 0 second sends in the provider's book | SEC-06 | Approvals stay valid | yes | L+S |
| N10-14 | Action made and sent in the gap; the same person gets a new proposal | Refused for 30 days, also by direct SQL as the sender | SEC-06 | D1.9 does not read `recovered_touches` | yes | L |
| N10-15 | Hole in the list, and the provider has no list | Tenant closed for sends; opens only after 30 days or by a written decision | SEC-06 | The hole is only a line in the log | yes | L |
| N10-16 | Opt-out by reply in the gap, which the provider does not send again | Found by fetching; without fetching the tenant stays closed | SEC-06 | R8 asks only for sent, not for received | yes | L; real provider S |
| N10-17 | Session, sign-in, step-up, repeat key from before the restore is used | 401; refused; refused; as §6.3 | SEC-07 | The old secret file stays | no | L |
| N10-18 | Platform stop pressed in the gap; released in the gap; never pressed | Pressed in all three cases when the first program starts | SEC-08 | R10 trusts the restored rows | yes | L+S |
| N10-19 | The platform stop is released before R8 is complete, by one person where two are needed | Refused | SEC-08 | The command does not look at the open steps | no | L |
| N10-20 | Temporal is ahead of the database; behind it; empty; an old worker answers late | Every open goal goes on once, none twice, no orphan | SEC-09 | A wait stands only in Temporal | yes | L+S |
| N10-21 | The old database comes back while the restored one works | No program connects to it; the provider refuses its keys | SEC-10 | R0 only stops programs and closes no login | yes | L+S |
| N10-22 | Record chain after a restore; old export checked | Goes on behind the last outside number; old export stays valid | SEC-04 | The chain goes on from T, so a number exists twice | no | L |
| N10-23 | Kill at K10-1 to K10-7, K10-10 | As in §14 | SEC-11 | A step notes "done" before it is done | yes | L |
| N10-24 | Drill with a time measurement: loss and duration | Both are in the record, with the size of the database | SEC-12 | The clock starts only when the restore command does, not at the outage | yes | **S** (locally only our own steps) |

**Going back, images, Terraform**

| No. | Case | Expected | Test | Planted fault | Exit | Where |
|---|---|---|---|---|---|---|
| N10-30 | Release N on the schema of N+1, declared as widening | Starts, whole suite of N passes | SEC-13 | The declaration is missing | yes | L+S |
| N10-31 | Migration declared as widening that narrows: column gone, stricter CHECK, right taken away | Red before the merge | SEC-13 | Only the text of the migration is searched | yes | L |
| N10-32 | Undeclared right too many on the newer schema | N refuses to start | SEC-13 | "Newer schema" switches the comparison off | no | L |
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
| N10-59 | Operator steps as a login without superuser | List of steps that fail, compared with the expected one | SEC-03 | A step ignores its error | no | L model, **S** real |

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

The security reviewer writes the binding list before code. GATE = in every gate run; MUT = planted fault must turn it red; KILL = with kills; **EXIT-S = belongs to the exit and is BLOCKED until it ran in staging.**

| ID | Marks | Proves | Cases |
|---|---|---|---|
| SEC-01 | GATE MUT EXIT-S | A restored database is noticed | N10-01 to -03 |
| SEC-02 | MUT EXIT-S | The right backup, whole | N10-04 |
| SEC-03 | GATE MUT EXIT-S | Rights and passwords after a restore; without a superuser | N10-05, -06, -59 |
| SEC-04 | GATE MUT EXIT-S | Taken away stays taken away; erased stays erased | N10-07 to -10, -22 |
| SEC-05 | MUT EXIT-S | The outside list | N10-11, -12 |
| **SEC-06** | GATE MUT EXIT-S | **Nothing is sent twice** | N10-13 to -16 |
| SEC-07 | MUT | Good only once | N10-17 |
| SEC-08 | GATE MUT EXIT-S | Starts stopped; a person releases | N10-18, -19 |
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
| SEC-21 | MUT | Entrance, limiter (S01-SEC-80, S02-SEC-59) | N10-53, -54 |
| SEC-22 | MUT KILL | Changing secrets | N10-55, K10-9 |
| SEC-23 | MUT | Temporal with sign-in (S03-SEC-59, -62) | N10-56, -57 |
| SEC-24 | MUT | Emergency access | N10-58 |
| SEC-25 | GATE MUT | Nothing personal in what is sent; ADR-010 gaps 1 to 11 | N10-60 to -62 |
| SEC-26 | MUT; N10-65 EXIT-S | Alarms; the backup can really be restored | N10-63, -65 |
| SEC-27 | MUT KILL | The monitor is watched (S03-SEC-61) | N10-64, K10-11 |
| **SEC-28** | **EXIT-S** | **Baseline with an agreed load. Local run: only "local measurement"** | N10-66, -67 |
| SEC-29 | KILL | Chaos and all locks at once | N10-68, -69 |
| SEC-30 | GATE | All gates of S01 to S09 pass with unchanged expected values, also with split programs | – |

**Demo `make demo-s10`** (local, invented data): goals, a send, an opt-out, an erasure, a stop → the database is lost → restored to a time before all of it → closed → the steps of §6.1 → the opt-out, the erasure and the stop are there again, nothing goes out twice → a person releases. Then the drill of §7.4. The first and the last line on the screen say: **"This is a rehearsal on one computer. It is not staging and proves no recovery time."**

## 17. What a green S10a would mean, and what not

| Exit of the blueprint | Proven by S10a | Not proven |
|---|---|---|
| "Restore drill passes" | Our steps, their order, their result, also with kills, on plain PostgreSQL 17.12 with a small invented database | Recovery of the managed service; its rights (§5.4); its time; a closed-off network; keys and second account; a real provider's list; that people can do it at night |
| "Rollback drill passes" | The older release works on the newer schema; no event, goal or workflow is lost | That the platform changes containers cleanly; its time; signed images |
| "SLO baseline measured" | **Nothing.** The script works, and we can compare releases | Everything |
| "Deployable staging release candidate" | Images, list of parts, Terraform "checked without an account" | That it can be deployed |

**So S10a leaves the exit open.** The gate record gets one table with the words "rehearsed" and "BLOCKED: B…", and no row "passed" for the exit.

## 18. Privacy (for the data map of S10)

| Data | Class | Where | Period |
|---|---|---|---|
| Backups | Everything that the database holds, all tenants | S10a: volume of the test. S10b: second account | Test: ends with the run. Staging 7 days. Real data: Q-324 |
| Outside list | IDs, hashes of addresses: personal | Outside the database | Longer than the oldest backup; Q-325 |
| `recovered_touches` | Hash of an address | Database; class `proof` in the erasure catalogue | As suppression (Q-298) |
| Logs, traces | IDs of people, unless replaced (Q-131) | S10a: file. S10b: Q-330 | The map proposes 30 to 90 days; not decided |
| Emergency access | Name of the person, reason, what was read | Outside the database | Open |
| New processors | Cloud, Temporal, telemetry, alarm service | – | One row and one contract each, before real data |

**A person who was erased is erased "in the database now, in the backups when the last old one ends, and again after every restore".** Whether that is enough: Q-324. Until then we never say "deleted everywhere".

## 19. Work packages

One owner per file. No code before the S09 gate is signed, which itself needs the outside tester. (a) = local, (b) = needs §3. **Order: G0; G3 and G6 first, because they change contracts; then G4, G5, G7, G8; G1, G2, G9, G11 beside them; G10; then G12.**

| ID | (a) Local, with invented data | (b) Needs the owner: line of §3 | Owned paths | Needs |
|---|---|---|---|---|
| G0 | Rulings, IDs, ADRs "restore" and "going back", section in ADR-003, data map, runbook texts | **B1**, answers to Q-317 to Q-330 | `docs/decisions/S10-*`, `docs/architecture/{ADR_QUESTIONS,S10_*,adr-0NN-*}`, `docs/security/PRIVACY_DATA_MAP_S10.md` | S09 gate |
| G1 | Images, list of parts, scans, comparison of two builds | Registry, signature: B2, B8 | `infra/images/**`, `tests/ci/check_images.py`, rows `sbom` in `Makefile` | – |
| G2 | Terraform with rules and stand-ins, never applied | Plan and apply: B1 to B5, B8 | `infra/terraform/**`, `tests/ci/check_terraform.py` | – |
| G3 | Epoch, check at each connection, outside list, migration 0012 (`database_epochs`, `journal_entries`, `recovered_touches`, `restore_steps`, `schema_compat`), more reading for the auditor role | Storage that nobody can overwrite: B2. **Owner's review of the rights before the merge** | `packages/persistence/**`, the `revenueos-audit` command (S9, path as there), `infra/local/s10-operator.sh` | G0 |
| G4 | Backup and recovery to T on throwaway stacks, checks R3, R4, run without a superuser | Managed database: B2, B4 | `infra/restore/**`, `tests/fixtures/restore/**` | G3 |
| G5 | Steps R5 to R12, comparison with the fakes, change of D1.9, end of approvals | Real provider lists: B16 | `infra/restore/reconcile/**`; trigger of S07 with its author | G3, S07, S08 |
| G6 | `schema_compat`, looser list of numbers in the API, comparison with declared rights, switch for new events, drill | The same with the deployment service: B2, B8 | `role_catalog.py` in `packages/persistence`, `store.py` in `apps/api` (one constant), `tests/failure_injection/test_s10_rollback.py` | G0 |
| G7 | Split relay, role of the worker, entrance, limiter, profile `staging` still refused | TLS name, web firewall: B2, B5. **Owner's review of the rights** | `relay.py`, `dispatcher.py` in `apps/workers`; `infra/edge/**`; a new file for the limiter in `apps/api` | G3 |
| G8 | Changing all secrets on throwaway stacks, emergency access with an invented second person | Secret service: B2. **A real second person: B9** | `infra/secrets/**` | G7 |
| G9 | Gaps of ADR-010, collector to a file, alarms, receiver | Target, phone, people: B10, B11 | `packages/observability/**`, `infra/observability/**`, `monitor.py` in `apps/workers` | G3 |
| G10 | Load script, local measurement, local chaos | **The baseline: B2, B13** | `tests/load/**`, `tests/failure_injection/test_s10_chaos.py` | G5 to G9 |
| G11 | TLS and credential per program against a local server with sign-in; actions per goal; retiring old histories | The service itself: B6 | `temporal_client.py` in `apps/workers`, `docs/runbooks/WORKFLOW_VERSIONING.md` | G0 |
| **G12** | – | **All of it:** building staging, rights test in the first hour, both timed drills, baseline, chaos on the real services, monthly test call. B1 to B11, B13; for H6 also B14, B15 | `infra/environments/staging/**`, evidence | All, and B1 |
| G13 | `make demo-s10`, `gate-s10a`, runbooks drilled by another agent | Runbooks drilled by a person: B9. Signature | `docs/runbooks/**`, `docs/evidence/S10_GATE.md` | All |

**Small enough?** If time is short, leave out G2 and the signature part of G1 until B1 exists; they prove little without an account. **Do not leave out** G3, G5 and G6: they change contracts that later data rest on, and they get dearer with every stage.

## 20. Where this design leaves its sources

| Source | Here | Why |
|---|---|---|
| B row S10 as one stage | S10a and S10b | `AGENTS.md`; Q-319 |
| B §13.5 "reconcile providers before replaying outbound" | Nothing is replayed; approvals are void | A replayed approval is the way to the second mail |
| R §4.6: release the hold after the comparison | The same, but the hold is the platform stop of S07, and roles, stops and opt-outs are applied again first | S07 and S09 did not exist then |
| R §4.6: local dump and restore from S03 on | Not done so far; here with recovery to a point in time | – |
| `DEPLOYMENT_PROFILES.md` §2.3: Temporal managed *or* own | Managed is recommended | §9; Q-322 |
| D-51: API and database are changed together | Ends for deployments beyond this computer | The ruling says itself: only while local |
| OD-12: no old history is ever removed | Ends with the rule in §9 | It was put to S10 |
| S9 §9.3: the chain goes on from its last number | After a restore it goes on behind the *outside* last number | Otherwise a number exists twice. **A seam with S09** |
| S7 D1.9 reads only dispatches | Also `recovered_touches` | **A seam with S07** |

### 20.1 Seams: what other stages must change

All of them are **proposals; none is agreed yet.** S07 and S09 are opened once more after the reviewer's look; the rows go in then, agreed with the S07 author.

| No. | What | Where | Who changes it |
|---|---|---|---|
| E1 | Rule D1.9 (nobody is written to twice within 30 days) also reads `recovered_touches`, and the sender's login may read it | S07 §4.3 D1.9, §4 rights; the change itself comes with migration 0012 | Author of S07 the text; S10 G5 the migration |
| E2 | An approval can end with the reason `restored`, and its action ends as "requires a person". "Again" is refused for it | S07 §7.1 states, §7.4, contract | Author of S07 |
| E3 | The restore command may write a stop with the reason `restored` into `platform_stop_events` and `stop_events`. A release is possible only when the restore has no open step | S07 §4.1, §8 | Author of S07 |
| E4 | A look-up of everything sent in a period, not only by `operation_key`: `list_sent(from, to)` in the adapter and the fake | S07 §10, `EmailPort` | Author of S07; S08 the same for the calendar |
| E5 | Fetching what came in during a period (Q-287) is also used by the restore; the fake can do it | S08 §1, Q-287 | Me |
| E6 | The auditor role reads the columns for the outside list | S09 §4.2 | Me; owner's review of the rights |
| E7 | The chain goes on behind the last *outside* number, with an entry for the lost ones; `verify` knows this entry | S09 §9.3, §9.6 | Me |
| E8 | "End all sessions of all tenants" and "new secret file" as one operator command | S09 §4.3, §5.2 | Me |
| E9 | A restored end of the last supervisor is refused by I2: it goes to a person; Q-317 | S09 §4.1 I2, §5.2 | Me |
| E10 | The erasure command takes an order from the outside list whose row in the database is gone | S09 §9.2, I3 | Me |
| E11 | `recovered_touches`, `journal_entries` and `restore_steps` get a class in the erasure catalogue | S09 §9.2 | S10 G3 |
| E12 | The public name for the check of `Origin` is a fixed value of the release; still no setting for another host | S06, `revenueos-web` | Me |
| E13 | Two constants in each migration (§7.3) | S05 §8, work package B3 | Author of S05, if agreed |
| E14 | `lock-rights` runs again after each restore | Nothing in S04; only the runbook of S10 | S10 G4 |
| E15 | Warning and end date for copies | `S04_LOCAL_UPGRADE.md`, "Going back"; text ready in `RUNBOOK_S04_GOING_BACK_WARNING.md` | Author of the runbook, after the S04 merge |

## 21. Remaining risks

| Risk | What stands against it | Rest |
|---|---|---|
| A rehearsal is taken for a recovery | Words in the record, N10-67 | People repeat good news |
| Up to 15 s of opt-outs lost if everything fails at once | Provider's list, tenant closed | Small, open |
| Managed database refuses `lock-rights` | First hour of the account | May overturn the choice of the service |
| One person holds account, restore, release and phone | B9 | Until then every "second person" is a text |
| Whoever controls the account controls everything, also the second one, if both have the same owner | Hardware key, alarm at sign-in | Open |
| The first real restore happens under stress | Commands instead of memory; monthly drill | Open |
| Outside list as a new collection of personal data | Hashes and IDs only | Q-325 |
| Migration 0012 touches triggers of S07 and the chain of S09 | Table §20.1, agreed with their authors before code | None agreed yet |
| A customer whose only supervisor has left stays stopped | Q-317, for the owner | Open until decided |

## 22. Not checked

- **Nobody has tried anything of this design.** Above all: the three facts of §5.1 after each kind of restore, the check at each connection, the journal's 15 seconds, the declared rights of §7.2, Temporal thrown away with the drafts S07 and S08, the entrance in the same task.
- The numbers N10-24, N10-35, N10-66 need a machine of their own; this shared computer has no room for them now.
- **S05 to S09 are drafts.** Table names and columns of theirs can still change. I read S05 only where the others name it.
- **Not reachable from here** (the network of this session does not allow the hosts): `docs.aws.amazon.com`, `www.postgresql.org`, `docs.temporal.io`. What rests on them is marked (search) or (unchecked):

| Question to be read up before code | Source |
|---|---|
| Does recovery on RDS change the timeline and keep the system identifier? How late is the newest restorable time? | RDS user guide, "Restoring a DB instance to a specified time" |
| May the main login change the rights of built-in functions? Is version 17.12 or a later 17 offered in the region (Q-41)? | RDS for PostgreSQL, `rds_superuser`, release calendar |
| Does a dump carry changed rights on built-in functions? | PostgreSQL 17, `pg_dump` |
| Do containers of one Fargate task share the internal address? | ECS, task networking |
| How narrow can a credential of the managed Temporal be? What are its promises for loss and duration? | Temporal Cloud, access and SLA |
| Can storage be protected so that not even the account's main login can delete? For how long? | S3 Object Lock |
