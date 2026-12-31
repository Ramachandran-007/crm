# Build plan after the architecture check (2026-12-31)
Decided by the orchestrator under the owner's instructions of 2026-12-30 and 2026-12-31 ("build the things parallelly, without
conflict"), open to the owner's objection. Open findings of the security part are not published before their fixes.

## Rules
1. **Building ahead is not advancing a stage.** Code of a later stage may be written on local, unpushed branches. It merges only
   after the gate of the stage before it, in the order S05, window 1, S06, S07, S08, S09, S10. New database rights stay a proposal
   until the owner approves the pull request that holds them. (Reading of S07:1092, S08:829, S09:730, S10:1096.)
2. **New files only in a lane.** No lane edits: root pyproject.toml, uv.lock, Makefile, .github, tests/ci lists, migrations,
   role_catalog.py, effect_guard.py, advisory_locks.py, contracts/__init__.py, events.py, columns.py, app.py, store.py,
   ADR_QUESTIONS.md, FROZEN.toml. What a lane needs there goes into its file HANDOVER.md, line by line, for the integrator.
3. **The machine is the narrow place.** Every test, type check, build or fault run of a lane goes through one shared lock:
   `flock <lock file> nice -n 19 bash -c 'ulimit -v 4000000; <command>'`
   (for node and browsers without the ulimit). So all lanes together use one core. No Docker, no database, no browser in a lane
   unless the orchestrator says so. DOCKER_HOST is set to an address that does not exist. Fault runs: TIMEOUT 300 s at most.
4. Contract first: the negative cases are written before the code. Synthetic data, fakes, no provider, no network.
5. A planted fault counts only when its own test fails in its own body; control green before and after; output kept.
6. The security reviewer never builds; a builder never reviews their own work. No model name, e-mail address, agent ID or scratch
   path in a file meant for the repository.

## Decisions on open points of the checks
| Point | Decision |
|---|---|
| Doubtful accounts have no screen | S06: "Needs you" shows them with the reason and the evidence. A person may answer "use", "do not use" or "leave open". Merging two companies and correcting an identity stay out until after S08 |
| Approval binds the message only | It binds a hash of the whole card (text, warnings, reason, evidence IDs, cost), checked in the deciding transaction. Goes into S07's design before E2 |
| Click protection | Counts only while the window has the focus; a press that began before does not count (I1) |
| Gestures | Touch and keyboard for start talking, pause, next. Never for approval, stop of all, money, rights, deletion. "Next" never lands on a deciding button. Camera: not now |
| Free design | Arrangement and theme as data from our blocks (LayoutV1), switched off until the owner approves the change of the UX contract (UX:353) with a pull request |
| Two agent releases at once; release per goal | L8 before the first real model, not before QA |
| Outage of a provider blocks goals for good | K3, K4 after S06b, before the first real model |
| RAG index, pgvector, fine tuning, semantic cache, Redis, pooler, partitions, streaming, OpenTelemetry SDK | Not now; the signs that change it stand in A2, A4, A6 |
| "Laya", "Jev" | Not adopted |
| Signals and incidents | Links to the existing records in one chain; automatic blocks only on signals no stranger and no honest mistake can cause |
| infra/** in the packages | No new folder under infra/. The packages use `tools/<name>/` |
| Accounts in S06a | Not shown; contract changes 1, 3, 4 of S05 section 9.6 go to S06b's contract, 2 into 0007 |
| S09 F1 | Two parts (0.12.0 and 0.13.0) |
| Voice at S10's entrance | A path of its own, 1 MiB, with the limiter |

## Needed before the owner's QA of the whole flow
S05 (B5 to B13) · window 1 · S06a, S06b with I1, I5, I6, I7 · S07 with I8 · S08 · the open findings of the security part ·
fair relay (A4-05) and safety lane (A4-04), because QA will press many buttons at once.
Everything else of the checks comes after that, and before real customers.

## Lanes from now
| Lane | Content | Folder |
|---|---|---|
| 0 | S05 as before | the folders of S05 and QA |
| 1 | S06: I1, then I6 a and c, I5 a and c, I7 a and c, I2 | s06 |
| 2 | S07 pure parts: decide_action, contact policy file, templates and rendering, table of steps; fake mail port only after Q-344's default is written down | lanes/s07 |
| 3 | S08 pure parts: opt-out detector and phrase list, matching, webhook signature, time rules for slots | lanes/s08 |
| 4 | Tools for building side by side: owners file and check, owners of ways in and out (SG1), connection budget (A4-02), release check (L2), script for window 1 (A4-09) | lanes/tools |
After S05 is merged: window 1 by lane 4 alone, then the waves of A4_CONCURRENCY_LOAD.md section 2.8.

## Additions of 2026-12-31, after the security review
- The security reviewer rated the points of the security part; they get their numbers and their fixes in the pull requests that close them.
- Corrections to A5 for whoever builds the guard (S09): reuse from another address alone is at most a middle signal, only reuse with
  another object is strong; application_name proves nothing; the guard asks one yes/no function instead of reading IDs of all tenants;
  no CREATEROLE, a definer function with a fixed list of logins only ends connections; failed sign-ins as the top N rows and one row
  "others"; the second hold on one person is a person's decision; the platform stop by code only on two strong signals that the
  database recorded itself; SG1 lists outbound names and addresses of each program too.
- Erasing a document: a person's request or a source taken back wins over a goal that still uses it (S09).

## Changes after the design review (REVIEW_ARCH.md, AR-01 to AR-19), 2026-12-31. These win over the text above
1. **Rule 1, exact form.** This changes the designs (S07:1092, S08:829, S09:730, S10:1096); it is not a reading of them. Ahead of a gate
   only: pure functions, texts, test data, tools, pages on fixtures. NOT ahead of the gate before it: migrations, rights, guard, sender,
   ingress, fakes of providers, routes, wiring. E3, D2 and D2b also wait for A1 to A3. Each author changes that line and names as its
   source the owner's words of 2026-12-31: "Then we can build the things parallely! Without conflict anything!" The limits in this
   rule are the orchestrator's decision, not the owner's words.
2. **Rule 2, turned round.** A lane only adds files that do not exist on its base commit. Everything that exists there is shared, also
   infra/local/**, test helpers, ledger.py, release.json, call_model.py, capabilities.py and the lock list. For the engine of a stage
   there is a second mode: one named owner per stage for the shared files, one stage at a time.
3. **Doubtful accounts:** before QA only "do not use" and "leave open"; no "use". needs_review also covers hostile pages and unclear
   identity. "Do not use" is a protective act: two halves, a place in the lock list, a line in D1, inside 0008.
4. **Starting the flow from the app (AR-01):** new piece S07-E14: the reader, the draft and the proposal card can carry outreach and
   meetings; the switch in S06 stays off until then. Author of S07 writes it, S06's author does the card.
5. **Card hash:** over the stored parts and the codes of the warnings, without fields that change by viewer or minute.
6. **One** package for the breaker (K3 with K4, in the database), **one** table for the feedback click (A3's L6 form; A1's I7b falls away
   as a table), in 0007 or 0008.
7. **Safety lane:** the 8 s limit does not apply to the second half of a stop (S07: 10 s); the lane is sized for two of them at once.
8. **Q-344 default** for pure parts: no own package, everything stays where S07 has it, until the owner decides.
9. **Window 1** is read by the security reviewer, because CI checks have paths written into them. Timed runs hold the CPU lock too.
10. **Owners for open work:** b parts of I5 to I7: S06 after B10. A4-04, A4-05: one builder after S05, before S06's gate. Wave 2: only E2 to E6
   beside C11.
11. **QA stand (new lane 5, after S06b):** a stand that stays up and shows whether every program runs; a tool that plays the customer
   (reply, opt-out, move a meeting); a test policy without the Mon to Fri window and a reset for the 30 day rule; a second supervisor in
   tenant A; prepared sentences for the mock; a list "not in this QA".
12. **QA with the mock** understands prepared sentences only. Free sentences need a real model, which needs the owner (provider, money) and
   K3, K4, L5, L8 and the gateway first.
13. **Frozen files (AR-20):** CAPABILITY_POLICY.md and UX_CONTRACT.md stay untouched. An answer of the owner that changes a rule goes into a
   new dated decision record that names the lines it replaces. Holds for S06 C0, S07 E0, S08 D0 and S09 F0.
