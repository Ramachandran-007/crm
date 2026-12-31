# Review of the build plan and the six area files

> **Status: design only, saved on 2026-12-31. Not in force, not signed, not built.** Written by one of six agents that each checked one area. Decisions in it are proposals; which of them count stands in `BUILD_PLAN.md`. Line numbers belong to the versions of that day.

2026-12-31. Independent reader, not the author of any of the files. **By reading only:** nothing was run.
Read in full: `BUILD_PLAN.md` (sha256 `e16a0727…`, with the additions after section 52), `BRIEF.md`, A1 to A6. Checked against S05 (v0.4.29 in the build tree; it is still being edited, so its line numbers can move), S06, S07 (v0.2.15), S08 (v0.16), S09, S10 (v0.18), the lock list v0.17, the blueprint and the S05 code. The designs were searched at the places in question, not read again in full.
Numbers after a colon are lines. "Not checked" means so. Findings have the prefix AR; no question numbers are taken.

**Result: the plan can go on, with changes.** Six points change it (AR-01 to AR-06). The rest are corrections for the authors.

---

## 1. Points that change the plan

### AR-01 (high). No design lets a person start the flow that the owner wants to test
- S06:281: "Outbound is always shown as **OFF** and is not a choice." The draft (S06, table in §4.2) holds industry, region, accounts, deadline and limit. It has no meetings and no outreach. A wish to contact people gets `cannot`: "Revenue OS can only research companies at this stage."
- S07:700 adds `execution.outreach` to the goal contract, and it needs `verified_meetings ≥ 1`. But no package of S07 or S08 changes the chat, the reader or the proposal card. E11 (S07:1081) has the approval card, open approvals and stops; D11 (S08:844) has replies and meetings.
- So "goal to confirmed meeting" starts only by `POST /v1/goals` from a script. In QA the first step is missing.
- **Change:** a new piece in S07, after S06b: two more fields in the reader's answer (number of meetings, test outreach), the row on the proposal card, the `cannot` text, mock scripts. Contract part in E2, reader in E7, card in E11, each named there. The outreach value must be a choice of the person on the card, never only a value from the model.

### AR-02 (high). "Use" for a doubtful account breaks the chain and the rule of evidence
The plan lets a person answer "use", "do not use" or "leave open".
- `needs_review` also covers a page that gave orders to the machine, an unclear identity, contradicting facts and an account without a company (S05:525, :545). "Use" would let all of these through with one click.
- The database refuses `qualified` unless all required criteria are met (S05:545). S07 takes only `qualified` accounts (S07:395). A meeting counts only with a foreign key to a `qualified` decision (S08 §8.4, row 4). So a "used" account would get no mail; or, if S07 were loosened, a mail and a meeting that can never count.
- A3's own default says the opposite of the plan: "the person's view is stored and shown, it does not count" (A3 §4, proposed questions). A1 offers only "Do not use this account".
- **Change:** before QA only "do not use" and "leave open", and the person's view stored and shown. "Use" is a question for the owner and needs its own design (which reasons may be overruled, by whom, what S07 and S08 then accept).

**"Do not use" is a protective act, and nobody has designed it as one.** A1-T12 asks that it also works after the approval. Then D1 must read it after a lock which the act also takes, and the act has two halves like a stop ("settled" yes or no). It needs a place in the lock list, a table, a right and a line in S07's D1. It belongs to E3 (0008), not to a migration of its own.

### AR-03 (high). Rule 1 does not read the designs, it changes them
- S07:1092: "**No code of S07 starts before the gates of S04 to S06 and the contact policy.** What can go on now: this design and its review, E0 as a draft, the owner's policy text." S08:829, S09:730 and S10:1096 say the same in short form. "May be written on local branches" is not a reading of this.
- Blueprint :1215 allows security and privacy review work beside "non-side-effect code" and says that "bypassing stage dependencies is forbidden". :1233 lets only S06 run ahead, as an isolated branch. The blueprint wins over the plan.
- S07's Q-241 names what waits for the owner's policy: "**The start of S07 code,** if the blueprint is read strictly."
- A4 §5 asked for a dated section "before lane 0 starts for S07 to S10". A6 §2.8 put it as an open question. The folder of lane 3 exists already (`lanes/s08/repo`), and I found no such section.
- **My view:** building pure parts ahead is safe. They have no effect, no right, no database and no merge. But the rule as written covers *all* code of a later stage, and the waves of A4 §2.8 use it for the engine (0008), S08's 0009 and the sender.
- **Change:** (a) limit the rule to pure functions, texts, test data and tools; (b) not covered before the gate of the stage before: migrations, rights, effect guard, sender, ingress, fakes that keep a record of sends, routes; (c) the owner's words that allow it, quoted with date, in a dated record, and one changed line in each of the four designs by its author. I have seen these words only as quoted by the orchestrator. (d) Not one line of this counts as "stage started" in a gate record.
- **The order of the locks.** The mark W stands until A1 to A3 have run. S07:1130 says which parts rest on it. So E3, D2 and D2b start only after them. The plan does not say it.

### AR-04 (high). The plan is not possible without the owner before QA, and does not say so
By rule 1 every merge needs a gate, and every gate below needs a person. "Ask me nothing before QA" and this plan cannot both hold.

| Before | Needs a person |
|---|---|
| S05 gate | Review of the rights (Q-199); owner's value; the owner and one domain reviewer judge the same 30 accounts (S05 §12, Q-192) |
| S06 gate | Rights (Q-225); two people with real devices (Q-221, Q-227) |
| S07 | Signed contact policy with **its own sentence on answers** (Q-241); **dated addition to the capability policy and ADR-011 for the test step-up** (Q-242: "the instruction of 2026-12-30 does not replace it"); Q-243, Q-247; rights (Q-244) |
| S08 | Rights (Q-266); two people for the opt-out sentences (Q-270); a sentence that no model reads replies (Q-281) |

Two of these stop the flow itself and not only the merge. Without Q-242 approving answers 403 (S07:476). Without the sentence in Q-241 every offer and invitation is refused by the database, so no meeting can be booked (S08:146-151).
- **Change:** one short page for the owner now, with these rows and a recommended answer for each. It is not a question about design; it is the list of signatures. Until Q-344 is answered the default is the "no" branch (blueprint §15.1): fakes outside `packages/integrations`, no package `channels`.

### AR-05 (high). Shared places without an owner in the plan: the middle parts of I5, I6 and I7, and A4-04, A4-05
- The plan needs I5, I6 and I7 before QA, but lane 1 has only their parts a and c. **Part b (route, right, table) has no lane and no wave.** QA would see pages on fixtures.
- I7b needs a table. A1 says "next free migration after 0007". That is 0008, S07's. Moving the numbers changes S07 to S10, which name theirs in many places ("from 0012 on"). **Change:** the table goes into 0007 (C9, same review Q-225) or into 0008. Subjects of S07 and S08 come with their stages.
- A4-04 and A4-05 stand under "needed before QA", but in no lane and no wave of A4 §2.8. **Change:** A4-05 directly after S05's merge, before S07's E9 (same files). A4-04 directly after window 1, before C10b and E10. Both by one builder, each a pull request of its own, never inside window 1, which must be moves only.
- **The waves contradict their own table.** Wave 2 runs "S07 engine" beside "S06b reading path". C11 changes `packages/{usage,agents,orchestrator}` and `apps/workers` (S06:955); S07's E7, E8 and E9 change `agents`, `orchestrator` and `apps/workers`. A4's table says for the workflow files "one after the other". **Change:** in wave 2 only E2 to E6; E7 to E9 after C11.
- **Rule 2 ("new files only") cannot carry the waves.** 0008, `effect_guard.py` and the wiring are changes of old files. After window 1 a stage owner must hold the shared files, one stage at a time (S05 → S07 → D2b → S09 → S10 for the guard). Write this down as a second mode beside "lane".

### AR-06 (high for the expectation, not for safety). What QA can type is very little
Up to S08 there is only a mock model and an invented source. S06's own words: S06 "cannot show that speech or free text is understood" (table in §1.1), and the mock "looks like understanding" (S06:1054). The voice mock returns a fixed text. So the owner's idea "what we tell, we get" cannot be tested by QA of S05 to S08 at all.
- **Change:** say this to the owner now, not at the handover. The handover names the sentences, industries and regions that work, and what "good" looks like for a sentence that does not. If the owner wants own sentences in QA, then a real model comes first, and with it K3, K4, L5, L8, the gateway of A2 §2.5, and the owner's decision on money and data. That is another plan with another end date.

---

## 2. Contradictions between the files or with a design

| No. | Where | What | Proposed |
|---|---|---|---|
| AR-07 | A2 K4 against A4-07 against A6 §1, §2.1 | A2: breaker in the **database**, one row per model. A4: in the **memory** of the worker, "not a shared breaker in the database". A6 calls the outage of a provider covered. A4 also counts "5 failures in a row"; the code gives up after **two** `model_error` in one phase (`runs.py`, `_outcome`), so A4's breaker opens after goals are blocked | A2 is right about the fault. One package, K3 with K4; A4-07 is dropped or becomes its pure part. A breaker row in the database is a new row that all tenants meet: it needs a place in the lock list, and must not be locked while `spend_months` is held |
| AR-08 | A1 I7 against A3 L6 | Two tables (`feedback_entries`, `quality_signals`), two event forms, two lists of reasons, two folders in the app for the same click. A1 stores a corrected value, A3 only a code | One. A1's form, A3's rules against false signals and its list of codes. L6 builds on I7's table |
| AR-09 | A4 §2.3 no. 5 against S07:680 | `transaction_timeout` 8 s for the API. The second half of a stop waits up to **10 s** in one statement. The time limit would end the connection, and the person would get an error in place of "it counts, not settled yet" | Limit above the longest wait that a design names (12 s), or 8 s only for ordinary routes |
| AR-10 | A4 §2.3 no. 1 against S07 §7.6, §8 | The safety lane has 2 connections. Two second halves of 10 s hold both, and the third stop waits over 2 s and gets 503. Also, one person with a script of pauses fills the 4 places; A5 §2.4 forbids limiting them | First halves only in the lane; second halves from the ordinary pool. In the lane at most one act of a person at a time; the next waits, it is not refused |
| AR-11 | Plan "approval binds the whole card" against S07's rights | The decision runs as `revenueos_approver`. That login reads `goals`, `tenants` and S07's tables (S07 decisions §4), not S05's facts and decisions, and of S08 only a few columns. It cannot build the card again. More reading under the locks of §5.5 also holds up a pause for longer | Hash over what is stored and cannot change (text, evidence IDs, reason, cost) plus the **codes of the warnings**. Under the locks only the warnings are read again. Name the new right in Q-244 and Q-266. A1's exception must be in the plan: fields that depend on the viewer or the minute stay out, otherwise every approval ends in 409. The stored hash is class `content` for erasing, as A3 says of `input_sha256` |
| AR-12 | Plan "gestures: start talking" by keyboard against A1 §2.1 no. 3 | A1: starting the microphone is class C, only by a press on the button itself | Keyboard only while the talk button has the focus. Add to the plan's "never": start, resume, stop of one goal, reject |
| AR-13 | A5 (open findings stay out of the public repository) against A6 RO-6 | A6 puts incident records into `docs/process/incidents/`, and the repository is public | Only the template and the check are public. A record goes in when the fault is closed |
| AR-14 | A3 L2 against S06b, S07 | If CI refuses every new prompt without an evaluation, the first prompts of S06b and S07 are red: their sets do not exist (A3 §1) | L2 has a named state "mock only, not evaluated", which the program refuses outside `local` and `test` |
| AR-15 | A4 §2.3 against S10 §11.3; A4-04 against A5 SG10 | "Exact" against "per process"; the limiter belongs to A4-04 in one file and to G7 in the other | A4-04 builds it, G7 loses it, S10's word is corrected |
| AR-16 | A1 I6 against the plan | "Needs you" shows accounts, but accounts are not shown in S06a | The kind "account" is switched on with S06b |

---

## 3. The "not now" with the highest risk

| "Not now" | Right? | Condition that must stand in the plan |
|---|---|---|
| **1. Outage of a provider blocks goals for good (K3, K4)** | Yes, with the mock | Nobody builds a real adapter, not even switched off, before K4 is merged. K3 changes a contract and the value lists of 0005, so it needs a contract number and a migration; neither has one today |
| **2. Two releases, release per goal (L8)** | Yes, as long as every upgrade stops **all** programs first (S05 §14). That is only a line in the runbook today: "a wrong order is not noticed by any program" (S05:992) | During QA fixes will be installed often. The upgrade command must refuse while an old program runs. Otherwise paid calls are lost and goals blocked, and QA reports it as a fault |
| **3. Watching (OpenTelemetry, and with it RO-7)** | The SDK: yes. **A dead worker that nobody sees: no** | A6: a stopped agent or activity worker is noticed by nobody. In QA a goal then stands still without a word. Before QA the small part is enough: the command that starts the stand checks every program and says which one is missing |
| **4. Pooler, partitions, Redis** | Yes | After S08 one set of programs has 49 connections, and an overlap 98 (A4 §2.3). The stand gets `max_connections` 200 on purpose |

Restore, disk and clock (A6) after QA: right, with invented data. Camera, answer cache, semantic cache, fine tuning, index, Laya and Jev: I agree.
Free design (LayoutV1) is not needed for the flow, but the owner asked for it in plain words. It belongs on the page of AR-04 as a row to sign, and on the list "not in this QA".

---

## 4. Shared files that the plan has missed

**The rule should be turned round.** A list of forbidden files is never complete. Better: *a lane may only add files that do not exist on its base commit;* `git diff --name-status` against the base shows only `A`. Lane 1 is the exception for `apps/web/**`, and `AppButton.vue` in I1 is one.

Missing in rule 2, all of them changed by two or more stages:
- **Contracts:** `goals.py`, `approvals.py`, `errors.py`, `workflow.py`, `validation.py`, `agent_answers.py`, `agent_runs.py`; `docs/contracts/schemas/**`; the version pins in the `pyproject.toml` of nine packages.
- **Persistence:** `catalog.py`, `roles.py`, `seed.py`, `goal_writes.py`.
- **Usage, policy, agents, orchestrator:** `ledger.py`; `release.json`, `release.py`, `tools.py`, `gateway.py`, `decision.py`; `call_model.py`, `context.py`, `mock.py`; `goal_workflow.py`, `activities.py`, `runs.py`, `timers.py` and the recorded histories.
- **Programs:** `consumer.py`, `relay.py`, `queue.py`, `dispatcher.py`, `monitor.py`, `purge.py`, `config.py`; in the API `capabilities.py`, `config.py`, `profile_safety.py`, `http_checks.py`, `bootstrap.py`, `cli.py`.
- **App:** `router.ts`, `text/en.ts`, `App.vue`, `package.json` and its lock.
- **Stand and tests:** `infra/local/**` (all `*-operator.sh`, `upgrade-local.sh`, `local-databases.sh`, `gate-fi.sh`), `tests/conftest.py`, `revenueos_testlib.py`, `revenueos_tokens.py`, `gate_exclusions.toml`, `tests/fixtures/**`.
- **Texts:** `CAPABILITY_POLICY.md`, `THREAT_MODEL.md`, `PRIVACY_DATA_MAP.md`, `STATE_MACHINES.md`, `MONITOR_FINDINGS.md`; `packages/evidence/DERIVE_VERSIONS.txt` (frozen, only grows); **the lock list.**

**The lock list is a shared file too (AR-17).** The model knows 57 paths. New locks or new inserts below `goals` in A1 to A6: "do not use this account", `feedback_entries`, `goal_releases`, the breaker, `input_sha256`, `security_signals` and the holds. Each needs its row, and a run of its pairs, before code. None of the six files says so.

**Window 1 (AR-18):**
- It is not only moves. Checks have these paths written in: `check_one_writer.py:59, :80`, `check_parent_rights.py:46`, `check_shared_rows.py:48`, `test_s03_source_checks.py:178, :483`, `test_s05_source_checks.py:18`, `test_monitor_db.py:868`. Their rules change with the split. So the security reviewer reads window 1, and each rule is broken once after the move.
- It creates empty packages (`actions`, `inbound`, …) that lanes 2 and 3 are filling now. **Lanes make no `pyproject.toml`;** window 1 makes the frame, the lane brings the files.
- Its list lacks `guard`, `apps/guard`, `quality`, `journal`, `apps/model-gateway` and `notify`. Do not add them now; but then there will be a window 2, and the plan should say so.
- It makes line numbers wrong: S06's prepared patches for `app.py` and `store.py`, S08's D2b (`ledger.py:211`, `store.py:345`), and every HANDOVER.md "line by line". Handovers name functions and tables, not lines.
- `tools/` as a new folder at the top is not in blueprint §15.1; :1146 asks for an ADR for changes of the layout. One sentence in the ADR of the window is enough. The scans (secrets, lint, types, imports) must include it; today's lists do not know it. S10's `infra/images` and `infra/terraform` stay allowed.

**The shared CPU lock covers only the lanes.** The timed runs of S05, QA and the lock proof do not take it. A lane then runs beside a timed run. Timed runs should hold the same lock.

**The order inside lanes 2 and 3 (AR-19):**
- S08:796 wants the security reviewer's binding list before code; I found no list for S07 or S08 in the working folders. Without it rule 4 is met only by the builder's own cases.
- `decide_action` waits for I8 and AR-02: excluded accounts and warnings change its table. E4 needs E2 (S07:1074). Begin with templates, rendering and the detector.
- The contact policy file may only be a version marked "not signed", for profile `test` (S07:840). The phrase list may not call itself tested before Q-270.

---

## 5. What QA of the whole flow would miss

| No. | Missing | Why | Needed |
|---|---|---|---|
| Q1 | Starting the flow from the app | AR-01 | New piece in S07 |
| Q2 | **A stand that stays up.** Demos are throwaway stacks, and in `demo-s08` a script plays all people (S08:825) | Nobody owns it | One command: all programs, seed, contacts imported, connectors, test policy, check that all run |
| Q3 | **Somebody who plays the customer.** Replies, chosen times, opt-outs and moved meetings exist only as test code (`tests/tools/callbacks`, S08:845) | Same | A small command or local page: reply with one of seven texts, say no, move the meeting to "in one minute", stay silent. Without it there is no reply and no counted meeting; times are offered 24 hours ahead at the earliest |
| Q4 | **Mails only Monday to Friday, 10 to 17; one mail per person in 30 days; 10 per goal, 20 a day** (draft policy, part E) | In the evening, at the weekend or in the second round nothing is sent, rightly, and it looks like a fault | A policy for `test` with a wide window. A command that makes the stand new, instead of loosening the rule |
| Q5 | After a stop is released, a waiting goal looks again "at the latest after an hour" (S07:683) | Tester sees nothing happen | Short timer in the stand, or a wake-up at the release. The screen says when it looks again |
| Q6 | Two people for one approval | The maker of the goal may not approve (Q-243). If somebody else than the maker chooses the answer, a third person is needed (S08:468), and S06's list has only one owner and one supervisor in tenant A | A second supervisor in the list; the test sheet names who does what |
| Q7 | Pages with real rows for "Needs you", "What was done", feedback | AR-05 | Part b |
| Q8 | A list "this is not in it" | Sign-in is choosing a name; no real model, voice, mail or calendar; no camera; free design off; no restore | One page with the handover |

Q2 and Q3 together are one package, "QA stand", owner: D12's builder with QA. The first form can come with S07, so that problems are seen before S08.

---

## 6. Not checked

- Nothing was run; every point is from reading. AR-09 and AR-10 are conclusions from the limits in the texts.
- Whether other packages of S06 to S08 mention outreach under another word; I searched for "outreach", "outbound" and "meetings".
- The web sources in A1 to A6, and A5's findings (section 52 of the security review was not read).
- The branches of S06 beyond their file lists. The content of the two lanes that have begun.
- How long any of this takes. A date for the handover cannot be given honestly before AR-04 and AR-06 are settled.
