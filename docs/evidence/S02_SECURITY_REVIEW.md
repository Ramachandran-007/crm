# S02 Security Review

Independent security reviewer. I do not write implementation or test code (D-07). Each section is append-only once issued (S01-ratified §8.6). Finding IDs continue the SR- series from `S01_SECURITY_REVIEW.md` (last used: SR-63); IDs are never reused.

## 1. S02 decision record, pre-commit review (2026-12-25)

**Scope.** Three uncommitted changes on top of HEAD `4b242b7` (merge of pull request 1):

| File | Change | sha256 of the reviewed version |
|---|---|---|
| `docs/decisions/S02-ratified.md` | new, 41 lines | `8a9e778ebf428311420fc5126edbd2f10e690ac0a99be71046ba3c9f5f9305ff` |
| `docs/architecture/ADR_QUESTIONS.md` | +25 −0 | `aea6a00c9956d5dc852264d50e6f18e40b478516ba3813493821f0c2b05d39de` |
| `README.md` | +2 −2 | `248fbf0607817eaddd64aceb2bcb69884322728c115dce1af6da7ce5d26c7dba` |

Reference: `docs/roadmap/README.md` (§4.1 and §5). The copy on disk is byte-identical to `git show ed6cbd1:docs/roadmap/README.md` (compared earlier in this review; sha256 `4cd6794a…7c4027a4`). Supporting sources: `S01-ratified.md` (line 5, D-01, D-02, D-19, D-23, D-24, §8.2 line 187, §8.6), the registered defaults of Q-11, Q-67 and Q-74 in `ADR_QUESTIONS.md`, ticket `s02-db-principals-design` in `docs/roadmap/03_SECURITY.md`, `S01_GATE.md` §11 and `AGENTS.md`.

### 1.1 Verdict

**Not approved to commit as it stands. Approved once changes C1 to C7 (§1.3) are made.** All of them are wording changes in the same three files. Five rulings (D-26, D-27, D-34, D-37, D-42) say something weaker or different from what the owner accepted. One ruling (D-40) could be read as narrowing S01-ratified §8.6. The ADR_QUESTIONS closing line and one README line state something untrue. Everything else is correct. I re-check the changed text before it is committed.

### 1.2 Checks and results

| # | Check | Result |
|---|---|---|
| 1 | Each ruling D-26 … D-42 matches its "Blocks S02 start: Yes" row and the §4.1 recommendation | **10 of 17 match** (D-28, D-29, D-30, D-31, D-32, D-33, D-35, D-36, D-39, D-41); a few added details only follow existing records (below). **5 differ** (D-26, D-27, D-34, D-37, D-42) → SR-64 to SR-68. D-38 matches, but see R3. |
| 2 | All 18 rows covered | **PASS.** §5 has 18 rows marked Yes. Row 1 (sign the S01 gate) is the prerequisite, and the record says it was met (`212312c`, `4b242b7`). Rows 2 to 18 map one-to-one, in order, to D-26 … D-42. |
| 3 | No conflict with S01-ratified, AGENTS.md, signed S01 conditions | **One required fix:** D-40 (SR-69). No other conflict found. D-27 amends §8.2 openly, which line 5 of S01-ratified allows. D-38 matches line 5 of S01-ratified ("this record wins until the artifact is amended"). D-38 leaves AGENTS.md's blueprint-over-kickoff rule as it is. §2 quotes the condition in `S01_GATE.md` line 208 word for word. Its reading ("blocks merging, not design or branch work") matches the owner's words. §3 does not widen anything AGENTS.md authorizes. |
| 4 | ADR_QUESTIONS append-only; IDs correct | **Append-only: PASS.** One hunk `@@ -454,0 +455,25 @@`, 0 lines removed. **IDs: PASS.** At `4b242b7`, Q-139 appears once (only in the "next free ID is Q-139" note) and Q-140 … Q-153 do not appear. `git grep` finds no use of Q-14x/Q-15x outside the register. Q-139 … Q-152 run without gaps and the next free ID is Q-153. Using IDs is consistent with the 2026-12-24 note ("take the next free IDs only when the owner takes them up"). **Content: one required fix** (SR-67, the Q-74 claim). |
| 5 | README statements true | Line 3 ("built and signed off") is **true**: `S01_GATE.md` §11, decision "Approved". Line 7 is **true** at this HEAD: S02 is design only, no S02 code has been committed, and the S01 approval date and section are correct. **Line 9 is now untrue** (SR-70). Line 7 also leaves out the conditions (R1). |
| 6 | Nothing private in a public repo | **PASS.** I grepped the three changes for e-mail patterns, URLs, the owner's handle or name, `ghp_`/`github_pat`/`sk-`, private-key headers, and "password", "secret" and "token": 0 matches. The record names no person; it says "the owner". |
| 7 | Reproduced the coordinator's runs | `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` → `404 passed in 26.48s`. `make scan-secrets` → `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`; self-tests ok. Values not printed. |

Some rulings add details that the row does not state. I accept these because each follows an existing record and none is weaker:
- D-26 "limited UPDATE": §4.1 lease row, the relay's columns follow the delivery contract.
- D-27 "with its role and its limits": the form §8.2 already uses for each URL.
- D-29 "producers stay strict": the text of Q-51.
- D-37 "app role's DELETE allowlist stays empty": the registered default of Q-67.
- D-39 "that do not exist yet": blueprint 009 and 014 already exist as `adr-009` and `adr-010`, so packs and HITL (D-24) remain, which is more exact than the roadmap's "all four".

### 1.3 Required changes

| ID | Where | Finding | Exact change |
|---|---|---|---|
| **C1 / SR-64** (Medium) | D-26 | §4.1 says "Take the registered default of Q-11". That default (ADR_QUESTIONS line 31) ends "documented RLS policy for that role, **audited**". D-26 leaves out "audited". D-26 also says the reviewer has "reviewed" the design, but Q-74's default and the `s02-db-principals-design` ticket ("done_when: security reviewer approves the design and the owner rules on the exception") require **approval**. Reviewing without approving is weaker. | Change "through one documented row-level-security policy" to "through one documented and audited row-level-security policy (the registered default of Q-11)". Change "until the security reviewer has reviewed the role design" to "until the security reviewer has approved the role design". |
| **C2 / SR-65** (Medium) | D-27 | §4.1 says "**You** append a dated section to the decision record naming each added string". The owner appends it. D-27 says only "in an appended section of this record", so an agent could append it. That removes the owner's checkpoint before each new role's migration, and D-26 and D-37 both depend on that checkpoint. | Change "Each new string is named, with its role and its limits, in an appended section of this record **before** the migration that needs it." to "Each new string is named, with its role and its limits, in a dated section that the owner appends to this record **before** the migration that needs it." |
| **C3 / SR-66** (Medium) | D-34 | The §4.1 rows behind this §5 row say "Quiet success … **with an audit row**". They also say "`reason_code` only as a fixed list of values, never free text, confirmed by the security reviewer". D-34 leaves out both. As written, a no-op pause, the safety control, leaves no audit trace at all, because D-36 audits only refused commands. | After "…returns the current state and adds no event" add ", and writes one audit record". Add the sentence: "If the command body carries a `reason_code`, it takes only values from a fixed list, never free text; the security reviewer confirms the list." |
| **C4 / SR-67** (Medium) | D-37 and the closing line of the new ADR_QUESTIONS section | The ADR_QUESTIONS line says "Q-67 and Q-74 (purge part) by D-37". Q-74 asks how a cross-tenant job works when every table is FORCE RLS. D-37 rules which role does the purge and what it is granted. It does not rule how that role reaches every tenant's rows, and D-26's single exception is "for event delivery" only. Q-74's own default still applies: per-tenant runs or a narrowly scoped role, either with security-reviewer approval. | In D-37 add: "How the purge role reaches every tenant's rows under FORCE RLS is not ruled here: Q-74 (purge part) stays open, and its default applies (per-tenant runs or one narrow policy, either with security-reviewer approval)." In ADR_QUESTIONS change "Q-67 and Q-74 (purge part) by D-37" to "Q-67 by D-37; Q-74 (purge part) only in part, because the cross-tenant mechanism stays open". |
| **C5 / SR-68** (Low) | D-42 | The owner accepted "yes for **documents and types** only, after the core contracts ticket, never on the gate's critical path". D-42 says "Contract or document work … No code from those areas". That is a different scope, attributed to the owner: it may or may not cover types. | Use the accepted words: "Documents and types only from other areas may be done during S02, after the core contracts are settled and never on the gate's critical path." If the stricter "no code" is wanted, add it as a separate line marked as an orchestrator default, not as the owner's ruling. |
| **C6 / SR-69** (Low) | D-40 | "Frozen records are listed in `docs/process/FROZEN.toml`" can be read to mean that a record missing from the list is not frozen. S01-ratified §8.6 freezes whole classes of records: signed or ratified decisions and gates, issued review sections, evidence logs and S00 deliverables. A list must not narrow that. | Add: "The list adds to S01-ratified §8.6 and never narrows it: a record that §8.6 freezes stays frozen whether or not it is listed." |
| **C7 / SR-70** (Low) | `README.md` line 9 | "Design proposals for stages S02 to S12 (**not ratified**, not implemented)" is no longer true: 17 of its recommendations are now ratified as D-26 … D-42. | For example: "Design proposals for stages S02 to S12 (not implemented; the decisions that blocked the start of S02 are ratified in `docs/decisions/S02-ratified.md`, the rest remain proposals): branch `claude/roadmap-s02-plus`, file `docs/roadmap/README.md`". |

This section issues SR-64 to SR-70. The next free finding ID is SR-71.

### 1.4 Recommended (not blocking)

- **R1** `README.md` line 7: "approved by the owner" is true but leaves out the conditions. The owner's conditions block merging S02 work until sessions use a non-admin account and `main` requires the owner's approval (SR-54, SR-63). Suggest "approved by the owner, with conditions that block merging S02 work (SR-54, SR-63), on 2026-12-25". The record's own §2 already says this.
- **R2** Q-149 asks "…and by whom?". D-39 rules when the records are written, not who writes them. Suggest the status "Resolved D-39 (timing); the author is not ruled".
- **R3** D-38 matches what the owner accepted. S01-ratified line 5 also says that "conflicts with the master blueprint are recorded here as explicit overrides". D-38 does not repeat this, so a disagreement nobody noticed could "win" silently. This is a question for the owner, not a change: should only an explicitly stated override win? Raise it as a new question (Q-153) in a later appended section, not in this commit.
- **R4** Cosmetic: the new ADR_QUESTIONS table has 4 columns where the earlier sections have 6 (its source is given in the prose instead), and the section starts after two blank lines. Both are acceptable.

### 1.5 Carried into the S02 design and contract reviews (no change to these files)

1. D-31: an opaque cursor must not hide a global or cross-tenant sequence (D-19).
2. D-34: the command contract must place `invalid_transition` and `version_conflict` in the Q-71 order. Authorization must be checked before the quiet-success no-op, so that, for example, a supervisor "resuming" a running goal is refused under D-35 rather than answered with success.
3. D-36: the contract must define "refused command". Refusals before a tenant is known (413, 415, 401) cannot write a tenant-scoped audit row under FORCE RLS; they need a defined record or must be excluded explicitly.
4. D-26 and D-37: each new role (relay, purge) needs its owner-appended D-27 section before its migration. The interfaces of the `s02-db-principals-design` ticket still apply: no `BYPASSRLS`, no `SECURITY DEFINER`, column-level grants, and predicates proven on the pinned PostgreSQL.
5. §4.1 also recommends that the relay enforces per-aggregate order and consumers reject gaps. D-31 does not ratify this, so under §3 of the record it is still a proposal. Designs that rely on it must say so.

### 1.6 Not done

- I did not edit the three reviewed files, did not commit, and did not touch GitHub.
- I did not read `docs/architecture/S02_DB_RELAY_DESIGN.md` or `S02_COMMAND_CONTRACT.md`; their review comes next.
- I did not read `infra/local/.env` and did not touch any container.

## 2. Re-check after C1 to C7, R1 and R2 (2026-12-25)

**Files re-checked** (HEAD still `4b242b7`):

| File | sha256 of the re-checked version | Diff against `4b242b7` |
|---|---|---|
| `docs/decisions/S02-ratified.md` | `7cdeff675adb122ee805fc14fd42dcb03506c12eb64b97d46bd358626439d1d3` | new, 41 lines |
| `docs/architecture/ADR_QUESTIONS.md` | `621cb6231a2cd816c1362c13209f1fdaf89b2410cab101eaf4c57549f41d23ca` | +25 −0, one hunk at the end, 0 lines removed |
| `README.md` | `bfb1a7900ad1ecb98e7a6a75700532a34ef613267f7ca4273a4d38dc1c374fbe` | +3 −3 (line 9 is now changed too, by C7) |

**Nothing else moved.** I took the current files and reversed only the requested replacements, one exact string each, each found exactly once:
- seven in `S02-ratified.md`: C1 has two, then C2, C3, C4, C5 and C6;
- two in `ADR_QUESTIONS.md`: R2 and C4;
- two in `README.md`: R1 and C7.

The results hash to the §1 sums: `8a9e778e…f9305ff`, `aea6a00c…b05d39de` and `248fbf06…ec7dba`. So no other byte in the three files changed.

**Each change, checked against §1.3 and §1.4:**

| Item | Result |
|---|---|
| C1 (D-26) | Done. The policy is "documented and audited (the registered default of Q-11)", and the security reviewer must have "approved" the role design. |
| C2 (D-27) | Done. Each new string goes in "a dated section that the owner appends … **before** the migration". |
| C3 (D-34) | Done. The quiet success "writes one audit record". The `reason_code` fixed-list sentence matches my wording. |
| C4 (D-37, ADR_QUESTIONS) | Done. D-37 states that Q-74 (purge part) stays open with its default. The register now reads "Q-67 by D-37; Q-74 (purge part) only in part, because the cross-tenant mechanism stays open". |
| C5 (D-42) | Done, verbatim: "Documents and types only from other areas …". The "no code" line is removed, not kept as an orchestrator default. That matches what the owner accepted. |
| C6 (D-40) | Done, verbatim. |
| C7 (README line 9) | Done, verbatim. The line is now true. |
| R1 (README line 7) | Done: "with conditions that block merging S02 work (SR-54, SR-63)". This matches `S01_GATE.md` line 208. |
| R2 (Q-149) | Done: "Resolved D-39 (timing); the author is not ruled". |
| R3, R4 | Not in this commit, as stated: R3 goes to the owner later as Q-153, and R4 is left as is. Q-153 stays the next free ID, and the register note still says so. |

**Wording added by these changes.** Every sentence the edits added either quotes the owner's accepted choice or keeps something open. No ruling is stronger or weaker than what the owner accepted. No new conflict with S01-ratified or AGENTS.md. Privacy grep (same patterns as §1.2 check 6) on the three changes: 0 matches.

**Commands, run in parallel after this section was written:** results in §2.1.

**Commit scope confirmed:**
- `README.md`
- `docs/architecture/ADR_QUESTIONS.md`
- `docs/decisions/S02-ratified.md`
- `docs/evidence/S02_SECURITY_REVIEW.md`

The two S02 design documents (`docs/architecture/S02_DB_RELAY_DESIGN.md`, `docs/architecture/S02_COMMAND_CONTRACT.md`) are **not** in this commit, and I have not reviewed them. No `docs/evidence/S02_GATE.md` exists and no new directory under `infra/` was created.

### 2.1 Command results and verdict

Both commands ran in parallel, after §2 was written:
- `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` → `404 passed in 26.14s`, exit 0.
- `make scan-secrets` → `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`, exit 0. No secret values were printed.

Since §2 was written, another agent's untracked file `docs/architecture/S02_COMMAND_CONTRACT.md` has appeared in the working tree. It is outside the commit scope. Stage the four files by name and do not use `git add -A` or `git add .`.

**Verdict: APPROVED TO COMMIT** the four files listed in §2. After this section, the file `docs/evidence/S02_SECURITY_REVIEW.md` is in its final form for this commit.

## 3. Design review: S02 command contract, ADR-011, ADR-012 (2026-12-25)

**Scope.** Three untracked files, on HEAD `513975c`. I did not edit them.

| File | sha256 |
|---|---|
| `docs/architecture/S02_COMMAND_CONTRACT.md` (701 lines) | `97b26177d0efd9b4f4e92cc3f6f9a51a9fd92e40964381e0e93b4e4c079e4aa8` |
| `docs/architecture/adr-011-human-approval-for-risk.md` | `5ef45f4567bc8f8cad8f623f55edfaad0ec289cb58a364cc65440d817605ed6c` |
| `docs/architecture/adr-012-industry-packs.md` | `8be515cdd59a3106318de4facc2af311c287aa8e0592902d87856302851de887` |

**What I judged it against:**
- D-26 … D-42, S01-ratified (D-01, D-04, D-19, D-23, §8.2, §8.5) and Q-71/Q-96;
- `CAPABILITY_POLICY.md` §2, §4 and §6, and `STATE_MACHINES.md` rule 5;
- the code: `hashing.py`, `jcs.py`, `capabilities.py`, `store.py`, `app.py`, `lifecycle.py` and migration `0001`;
- my §1.5 points.

`S02_DB_RELAY_DESIGN.md` is not reviewed here (§3.6).

### 3.1 Verdict

**Command contract: not accepted yet. Accepted once SR-71 to SR-73 are fixed in its text.** The design is sound on the points that matter most:
- Authorization comes before state and existence.
- Cross-tenant answers are identical 404s.
- Every applied, no-change and refused command is audited in the right transaction.
- The resume target is checked against exactly `{planning, running}`.
- The event read cursor is per goal.

**ADR-011: accepted as Proposed once SR-74 is fixed. ADR-012: accepted as Proposed, no change.** Both are marked Proposed. ADR-012 decides nothing beyond S02 except restrictive principles taken from blueprint ADR-008.

### 3.2 Checks, with evidence

| Topic | Result |
|---|---|
| Authorization, no-op success and existence disclosure | **PASS.** Step 4 (tenant status, agent, capability) and step 6a (resume permission) both come before idempotency (7), validation (8) and lookup (9). So a 403 never depends on the goal's state or existence. There is no no-op resume: rule 6 refuses resume of a goal that is not paused, so a supervisor gets the D-35 403 whatever the goal's state. That answers my §1.5 point 2. A no-op pause or cancel needs a role that may pause or cancel anyway. `version_conflict` and `invalid_transition` are reached only after the tenant-scoped 404, so they reveal nothing across tenants. |
| Second 403 after the body parse (6a) | **Security: acceptable.** It is the earliest point where the command is known, and it runs before the idempotency replay, so a principal who has lost a right cannot get a stored answer (NEG-29). An exactly-`"resume"` match cannot be bypassed by spelling, because step 8 accepts only the three lower-case values. Duplicate `command` members are refused at parse: `jcs.py` raises `json_duplicate_key`, read in the code. It is still a change to the ratified Q-71 order, so the owner must rule (§3.5 O1). |
| Goal id in the fingerprint | **Needed, and S01 is unchanged.** Scratch run with `apps/api/.venv/bin/python -I` and contracts 0.3.2. The E1 body without a path member gives `40745c3f141ac291407b0a1b0b67b2b24073b0d0fe4daf4439d7422d95fd328b` for every goal. With the path member the two goals give `e28fe216…d0d93527` and `60529740…0973d3372`, exactly the contract's vectors. For `/v1/goals`, a material without a path member equals today's `request_fingerprint` output (`True`), so S01 records and golden vectors keep their values. One gap remains: SR-72. Amending D-01 is the owner's call (O2). |
| "Command key reused on `POST /v1/goals` gives 500" | **Confirmed, for a 0.3.2 API reading a record a command wrote.** `store.lookup_request` → `_stored(row)` runs before `decide_existing` compares the fingerprint. In the scratch run, `_stored` raises `RuntimeError` for `response_status` 200 and `ValidationError` for 202 with a command summary. Neither is caught before `RequestContextMiddleware`, so the answer is 500 (`app.py` line 322 comment). It cannot happen at HEAD, because the `goal_requests` CHECK allows only 202 (migration `0001` line 108). It becomes real once commands share the table, or after a rollback (merge condition M1). |
| `reason_code` list (D-34) | **Confirmed by the security reviewer**, with these conditions: (a) the six values of §1.1, with the per-command table, are a closed enum in `packages/contracts`; (b) the field is required; (c) it is never used in any decision (stated in §1.1); (d) a new value needs a contract MINOR, reviewer confirmation, and consumers deployed before producers (§8 already says so). Do **not** tie `security_compliance` to `safety_stop`: a safety stop must never fail on a wrong reason. `review_completed` on resume is only a label, and ADR-011 item 6 keeps it from being an approval. |
| Refusal reasons (§6.3) and what can be audited (§6.4) | **Confirmed** as the D-36 fixed list. The boundary is right: 404 route, 405, 413, 415 and 401 (including an unknown tenant) have no trusted tenant and stay log-only. 500 and 503 are not refusals. Everything from step 4 on is audited, in the caller's tenant, before the response, with 503 if the audit write fails. That answers my §1.5 point 3. |
| Audit flooding without a limiter | **Accepted for S02 local only** (SR-75). Each refusal is one fixed-shape record with no request text (§6.2), so the size per request is bounded, but the count is not. |
| Event read cursor (D-19, D-31) | **PASS in design.** The cursor is opaque, carries the goal id and a per-goal position, must not reveal a number shared between tenants, is checked against the path without a lookup, and is not a permission. That answers my §1.5 point 1. One test is missing: SR-73 (d). |
| Role override rule | **Confirmed (O8 of the contract).** Two rules win over the S01 union: a token holding `agent` sends no command, and `enterprise_supervisor` blocks resume. This matches `CAPABILITY_POLICY.md` §4 (agent D, supervisor A\*, A\* = D until step-up, §6). The policy itself remains inconsistent across routes: SR-76, owner. |
| Consumer tolerance (D-29) | **PASS for consumers.** Unknown fields are accepted and dropped inside `payload` only. The envelope is closed, producers are strict, the number rule applies inside unknown fields too, and a dropped field never becomes authority (T2). The text uses D-38 explicitly against blueprint §9.3. **The relay is wrong:** SR-71. |
| State table | **PASS.** I re-counted: 30 cells, of which 12 applied, 2 no change, 15 refused and 1 decided by §2.2. `paused_budget` follows S01-ratified §8.5 (cancel always possible, alert on an invalid stored state). `blocked` resume is refused, which is stricter than `STATE_MACHINES.md` rule 5 and acceptable as a restrictive default. |
| The 50 negative cases | **Good, but not sufficient:** SR-73. |
| ADR-011 | Status Proposed. Items 4 to 7 match D-28, D-32, D-35 and D-36. Two problems: SR-74. |
| ADR-012 | Status Proposed. Its code facts are true, read in the code: migration `0001` line 81 pins the pack with a CHECK; `GoalType` and `S01_GOAL_TYPES` are in `goals.py`; the example manifest exists; there is no `packs/` directory. It builds nothing in S02. |

### 3.3 Must fix before the design is accepted

| ID | Where | Finding | Exact change |
|---|---|---|---|
| **SR-71** (Medium) | Contract §8, consumer rule 1 | "This includes the relay, if it rebuilds the envelope from a row." The consumer function **drops** unknown payload fields. A relay that used it would deliver altered events, so consumers would no longer see what the producer committed. The relay is transport, not a consumer. | Replace the sentence with: "The relay never drops, adds or rewrites a field. It delivers the stored envelope and payload exactly as committed and does not parse the payload with the producer model. Unknown payload fields are dropped only inside each consumer, after delivery." Add the test of SR-73 (i). |
| **SR-72** (Medium) | Contract §1.3, path member | The protection in NEG-10 depends on every call site passing the path. As described, a call that leaves out `path` for `/v1/goals/{goal_id}/commands` silently gives the old, goal-independent fingerprint. The text also does not say how the goal id is normalised before step 8 has validated it. | Add three rules. (1) `request_fingerprint` raises `ValueError` (a programming error, so 500) unless the `path` keys equal exactly the `{…}` parameters of the template; a template without parameters takes no `path` member. (2) If the path id is not a UUID, a found key is answered 409 without computing a fingerprint; an unused key goes on to 422. (3) A UUID in any letter case is lower-cased and hyphenated before hashing, so the same goal in upper case replays. Golden-vector tests: the two new vectors, and every existing S01 vector unchanged. |
| **SR-73** (Medium) | Contract §10 | Cases are missing for controls the design relies on. | Add: (a) a body with a duplicate `command` member (`"pause"` then `"resume"`) gives 422 `body_invalid` at parse, never reaching 6a; (b) `SUP` resumes a `running` goal, an unknown goal and a tenant-B goal: three identical 403s with `step_up_unavailable`; (c) `GET …/events` for each role of §3, and for `[business_owner, agent]` as ruled under SR-76; (d) the cursor's decoded content holds only the format version, goal id and per-goal position, and two tenants' goals at the same position give cursors that differ only in the goal id (D-19); (e) the same key value used in tenant A and tenant B gives two independent 200s; (f) the same key with the path id in upper case replays (SR-72); (g) 413, 415 and 401 on the command route write no audit record, and a forced 429 writes exactly one `rate_limited` record; (h) audit records stay within a fixed size whatever the request size, so values that fail validation are stored as `null`; (i) a payload with an unknown field reaches the consumer boundary byte-equal to the committed row (SR-71). |
| **SR-74** (Low) | ADR-011 | (1) The rollback plan says the route "can be removed without touching S01". The contract's §9 says a plain return to 0.3.2 is unsafe: the old API answers 500 on a key a command stored, and old readers reject the new events. (2) Decision item 3, "An agent never … sends a goal command", decides beyond S02. The policy cell is D today (`CAPABILITY_POLICY.md` §4), but "never" also closes off a later system or agent safety stop, which the roadmap leaves open. | (1) Rollback plan: "Removing the route keeps the 0.4.0 stored-record handling (fingerprint compared before the stored body is parsed) and event readers that accept the three new types. A plain revert to 0.3.2 is not safe (`S02_COMMAND_CONTRACT.md` §9)." (2) Item 3: "In S02 an agent sends no goal command (`CAPABILITY_POLICY.md` §4, D); any change needs a new ADR and an owner ruling." The rest of item 3 stays. |

### 3.4 Must fix before code merges

- **M1** (NEG-13, confirmed in §3.2). The 0.4.0 store compares route and fingerprint **before** it parses a stored body, for both routes. The `goal_requests` CHECK is widened only to the two statuses actually used.
- **M2** `COMMAND_CHECK_ORDER` is tested to be `ERROR_CHECK_ORDER` with steps 6a, 9, 10 and 11 inserted and the ratified steps in their order, not as an independent list. The three tests §9 names are widened, not weakened.
- **M3** In consumers, dropped payload fields are **counted** (a metric, no names or values). "May count" becomes "must count", so that a producer bug or tampering, such as T2's foreign `tenant_id`, is visible.
- **M4** Every point in §3.6 is checked in the review of `S02_DB_RELAY_DESIGN.md`.
- **M5** The security test list (`S02-SEC-nn`, D-41) is written by me and covers SR-71 to SR-73 before the first S02 code PR.
- **SR-75** (Low, accepted risk). Unlimited refusal audit without a rate limiter is accepted for local S02 with synthetic data only. **It expires at the first non-local deployment**: by then a limiter must sit in front of the audited refusals, and the 429 audit form must be decided (contract question 6).

### 3.5 Questions only the owner can decide

| # | Question | Security reviewer's position |
|---|---|---|
| O1 | Contract Q3: accept the second 403 (6a), which amends the ratified Q-71 order? | No objection. Alternative that needs no amendment: put the command in the route (for example `POST /v1/goals/{goal_id}/commands/resume`), so that step 4 decides it. That changes `CAPABILITY_POLICY.md` §3's single endpoint. |
| O2 | Contract Q4: amend D-01 so that the fingerprint has a path member? | No objection, with SR-72. Alternative that needs no amendment: a required body field `goal_id` that must equal the path (422 otherwise). The body hash then binds the goal. |
| O3 | Contract Q1: is it accepted that no resume can succeed through the product in S02 (D-28 with D-33)? | It is consistent. The gate evidence must say that resume success was tested on fixture rows only. |
| O4 | Contract Q2: is resume of a `planning` or `running` goal refused? | Agree with refusing it (the restrictive reading). |
| **SR-76** (Low) | A token holding `agent` together with a human role may create and read goals in S01 (union, `capabilities.py`), but may send no command in S02. `CAPABILITY_POLICY.md` §2 says an agent is a separate service identity. Should such a token be refused at authentication on every route? That changes S01 behaviour. | Prefer refusing it at authentication on every route. Until ruled, the contract's command exception stands, and SR-73 (c) records the event-read behaviour. |

### 3.6 Points to check against `S02_DB_RELAY_DESIGN.md` (not reviewed yet)

1. One interrupted-status column holding `accepted`, `planning`, `running`, `awaiting_approval` and `blocked`. Its relation to the stored previous state of `paused_budget` (`STATE_MACHINES.md`): one column or two, never inferred.
2. The `goals` UPDATE grant covers exactly the columns the transitions write (the roadmap's S02-SEC-01).
3. The shared key space stays in `goal_requests`, which the D-37 purge covers; there is no second key table.
4. One transaction holds the goal update, `domain_events`, `outbox_events`, the key record and the audit record. A refusal's audit record goes in its own tenant transaction, and the write succeeds for a suspended tenant.
5. The audit table: no FK from `goal_id`; the app role may only INSERT (no UPDATE or DELETE); it is tenant-scoped under FORCE RLS; the relay cannot read it.
6. `domain_events` has a per-goal unique `(goal_id, aggregate_version)`. Pre-S02 `goal.created` rows are backfilled. No global or cross-tenant sequence is exposed through the cursor (D-19).
7. No path changes `row_version` without writing an event.
8. The relay forwards payloads unchanged (SR-71). The relay role reads only `outbox_events` and cannot read business data (D-26).
9. Each new role (relay, purge) has an owner-appended D-27 section before its migration. No `BYPASSRLS` and no `SECURITY DEFINER`.

### 3.7 Not done

- No product code or tests exist for this contract, so locking, races, rollback, audit writes and 404 timing are unverified.
- My scratch script is `/tmp/claude-0/s/832309527989/scratchpad/s02review/check_fp_store.py`, run with `-I` outside the repository.
- I did not commit, did not touch containers or `infra/local/.env`, and did not create `S02_GATE.md`.
- This section issues SR-71 to SR-76. The next free finding ID is SR-77.

## 4. Role-design review under D-26: `S02_DB_RELAY_DESIGN.md` (2026-12-25)

**Scope.**
- Reviewed: `docs/architecture/S02_DB_RELAY_DESIGN.md` (718 lines, sha256 `499e0446b39ad6d9aa727f431fe50a652d6fa4ca471b8f22da0e7ed5cea78419`), on HEAD `513975c`. I did not edit it.
- Checked only at the interface: `S02_COMMAND_CONTRACT.md`, which is being revised for SR-71 to SR-74.
- Checked against: D-26, D-27, D-30, D-37, D-19, Q-74, S01-ratified §8.6, `AGENTS.md`, the S01 tests, and my §3.6 points.

**My own run.** I used my own throwaway container, `s02rev-549d491d`:
- Image: the pinned `postgres:17.12-bookworm@sha256:1eff563f…dfc50d7`. Setup: the repository's `infra/local/db/init`, a random loopback port in 41000–58999, and random passwords.
- Afterwards I removed it with `docker rm -f -v` and deleted its password file. `revenueos-local-postgres-1` and `infra/local/.env` were not touched.
- Migrations: 0001, 0002 and `env.py` are byte-identical to the repository (`cmp`). 0003 is the designer's scratch file, which I read in full. It matches §1.2, §1.4 and §2.
- Probes: my own scripts in `/tmp/claude-0/s/832309527989/scratchpad/s02review/db/`, `r0`–`r7`. Outputs are in `out_r2.txt` and `out_r3.txt`.
- I did not use the designer's probe scripts or outputs as evidence. Seed: three tenants with two S01-shaped goals each, plus one goal with an expired key in each of A and B.

### 4.1 Verdict

**Role design: approved after the listed changes.**
- SR-77 and SR-78 must be fixed in the design text before it is accepted.
- SR-79 must be fixed, or the owner must accept it explicitly under OQ-6.
- The relay role is as narrow as the design says. I reproduced every key claim.
- **Q-74, purge part:** I approve the narrow policy pair (permissive plus restrictive, DELETE only, no SELECT). Condition: SR-77.
- Building may start once this section's must-fix items are in the design and the owner has appended the two D-27 sections.

### 4.2 What I reproduced (my output)

| Claim | My result |
|---|---|
| Migration order and guard (§2.7, F4) | `upgrade head` without roles: `role "revenueos_relay" does not exist`, still at 0002. Without the backfill policies: `check constraint "m0003_all_copied" … is violated`, still at 0002. With step A: head. Ledger 8 = outbox 8; all 14 columns compared, 0 differ; 0 `m0003` policies and 0 `m0003_copied` columns left. **F4 is true:** as the owner, `SELECT count(*) FROM outbox_events` = 0 under FORCE. A new FK to an **empty** RLS-forced parent was added with `convalidated = True` while 8 child rows existed (rolled back). `env.py` runs one transaction (`transaction_per_migration=False`, `transactional_ddl=True`). |
| Relay, no context | Sees the 7 then 6 unpublished rows of 3 tenants (count, `DISTINCT tenant_id`). `SELECT payload / event_type / actor_id / correlation_id / *`, a `WHERE` on payload, and `UPDATE … RETURNING payload`: all 42501. SELECT on `goals`, `goal_requests`, `tenants`, `audit_log`, `domain_events`, `consumer_inbox` and `alembic_version`: 42501, also with `app.tenant_id` set. UPDATE of `tenant_id`, `aggregate_id`, `occurred_at`, `payload`, `event_type`: 42501. INSERT, DELETE, TRUNCATE, CREATE TABLE, CREATE TEMP TABLE, CREATE FUNCTION: 42501. |
| Relay, SET ROLE and RLS bypass | `SET ROLE` to app, owner or purge, and `SET SESSION AUTHORIZATION`: 42501. `row_security = off` then SELECT: 42501. Publishing with `now() ± 1 day`: 42501. |
| Relay sets `app.tenant_id` (F1) | After I committed one published A row: visible with no context 0, with context A 0; un-publish with context A: rowcount 0. The restrictive policy is load-bearing (see the purge row below for the same pattern). |
| Error and catalog side channels | `WHERE (CASE WHEN published_at IS NOT NULL THEN 1/(attempts-attempts) ELSE 1 END)=1` gives no error, so the RLS quals run before user quals and there is no oracle. A CHECK violation (lease pair) returns 23514 **without** a `Failing row` DETAIL. `pg_stats` for `outbox_events` and `goals`: 0 rows. Another role's query text in `pg_stat_activity`: 0. **Residual:** `pg_stat_user_tables.n_live_tup` and `pg_class.reltuples` show the total rows of `goals`, `goal_requests`, `audit_log` and `outbox_events` across all tenants. `EXPLAIN` shows row estimates. `pg_policies` is readable. This is PostgreSQL's default, and applies to every role (SR-82). |
| Relay powers the policies cannot stop | **Proven (rolled back):** the relay clears a quarantine (rowcount 1). It marks every unpublished event of tenant B published **without delivery** (rowcount ≠ 0): event suppression by a faulty or compromised relay. The ledger keeps the events, so this is detectable, but nothing detects it yet (SR-78). |
| App role | Updating B's goal in context A: rowcount 0; own goals: 3. UPDATE of `tenant_id`, `original_intent`, `goal_spec`, `max_model_spend_minor`, `deadline`, `industry_pack`, `created_at`: 42501. `audit_log`: SELECT 42501; INSERT own tenant 1; for B in context A 42501; with no context 42501; for a **suspended** tenant in its own context 1; `INSERT … RETURNING` 42501 (the API must not use RETURNING). UPDATE, DELETE and TRUNCATE on `audit_log`, `domain_events`, `outbox_events`, `goal_requests` and `consumer_inbox`: 42501. Inserting a pre-published outbox row: 42501. Without context the app sees 0 tenants and 0 outbox tenant ids. |
| OQ-2, both strings in one process | The relay listed 3 tenant ids. The app string, setting each in turn, read the intent of all 8 goals of all 3 tenants. The app role alone cannot enumerate tenants (previous row). So a compromise of the relay process gives read and write of **every tenant**, within the app role's rights. |
| Purge role | `DELETE FROM goal_requests` with no context: rowcount 2, the expired keys of A and B only. With context A: also 2. `DELETE … WHERE expires_at <= now()`, `WHERE tenant_id = …`, `WHERE ctid = '(0,1)'`, `RETURNING id`, `SELECT 1`: 42501, so no predicate can be used to read anything. DELETE on `goals`, `outbox_events`, `audit_log`, `tenants`, `domain_events`, and UPDATE or TRUNCATE on `goal_requests`: 42501. A second connection is refused (`too many connections for role "revenueos_purge"`). **Restrictive policy dropped (superuser, rolled back), context A:** DELETE 4, the 2 expired keys plus A's 2 live ones. So the restrictive policy is load-bearing. |
| S01 API on the 0003 schema | An S01-shaped write (goal plus outbox row, no ledger row) fails with `23503 … outbox_events_in_ledger_fk`, and nothing is stored. |
| Downgrade guards | With an audit row: `m0003_down_audit_empty` violated, stays at head. With a goal that left `accepted`: `m0003_down_no_goal_moved`. With a command key (status 200): `goal_requests_response_status_check`. With none of these: back to 0002, and upgrading again works. After downgrade the app's privileges equal S01 exactly: `tenants` SELECT; `goals`, `goal_requests`, `outbox_events` SELECT and INSERT; `alembic_version` SELECT; no column grants. Only the four S01 policies remain. **But `revenueos_purge` keeps DELETE on `goal_requests`** (SR-77). |
| D-19 | 0 sequences in `public` at head. |
| `check_migrations.py` | On the 0003 tree: `5 file(s) scanned, 0 finding(s)`, exit 0, so the claim is **true**. **But the scan is blind** to widening. A probe migration (never applied) with `CREATE POLICY … USING (true)` on `goals`, a permissive `USING (true)` policy on `audit_log` for the relay, table-wide `GRANT UPDATE ON goals TO revenueos_app`, `GRANT SELECT ON audit_log TO revenueos_relay`, `ALTER POLICY goals_tenant_isolation … USING (true)` and `DROP POLICY goal_requests_purge_limit` gave **0 findings**. `NO FORCE`, `GRANT DELETE` and `BYPASSRLS` are caught, 1 finding each (SR-80). |

### 4.3 Must fix before the design is accepted

| ID | Finding | Exact change |
|---|---|---|
| **SR-77** (Medium) | **Downgrade, or step B run before 0003, leaves the purge role with DELETE but without its two policies.** The S01 tenant policy applies `TO PUBLIC`, so the purge role then deletes **every** key, live or not, of any tenant it names in `app.tenant_id`. Proven on the downgraded schema: no context 0 rows; context A 3 rows, 2 of them live (rolled back). Deleting a live key breaks D-01: a client retry then creates a second goal. | (1) The 0003 downgrade revokes the purge grant, `REVOKE DELETE ON goal_requests FROM <purge role>`, before it drops the purge policies. A revoke widens nothing. (2) Operator step B refuses unless both `goal_requests_purge` policies exist with the §1.4 text, and step A refuses to grant anything on tables. (3) The purge command's startup check fails if either policy is missing. Add N-41: purge on a downgraded schema deletes 0 rows in any context. |
| **SR-78** (Medium) | **D-26 now says "documented and audited" and "approved" (C1). The design defines neither.** Its status line still says "reviewed". The relay can mark any tenant's event published without delivering it (proven), and nothing would notice. | (1) Status line: "Nothing here is built until the security reviewer has approved the role design (D-26)". (2) Add a definition of "audited": (a) N-16 becomes a pinned catalog test of the four policies (name, table, role, command, kind, exact text), all table **and column** grants of the three roles, and the role attributes; (b) every relay state change (acknowledge, fail, quarantine, sweep) writes one log record with event id, tenant id and outcome, without payload; (c) a reconciliation check, run by the relay at startup and in run-once mode, alerts on any published outbox row that has no inbox row for every subscribed consumer. Add it as N-42. |
| **SR-79** (Low) | "Nobody releases a quarantine in S02" (OQ-6) is not enforced: the relay role can clear one (proven). | Add `CREATE POLICY outbox_events_relay_no_release ON outbox_events AS RESTRICTIVE FOR UPDATE TO revenueos_relay USING (quarantined_at IS NULL) WITH CHECK (true)`. Proven in a rolled-back transaction: release 0 rows; quarantining and publishing still 1 row each; quarantined rows stay visible to the claim's hold rule (3 seen). Or the owner accepts the gap explicitly under OQ-6. Either way it goes into the policy count of OQ-1. |

### 4.4 Must fix before code merges

- **SR-80** (Medium). `check_migrations.py` gets a policy-and-grant rule, as in proposed row S02-SEC-31:
  - any `CREATE`, `ALTER` or `DROP POLICY` whose name and text are not on a pinned allowlist fails. The allowlist is `<table>_tenant_isolation` in the D-05 form, the policies of §1.4 and SR-79, and `m0003_backfill` in 0003 only (created and dropped in the same file);
  - a table-level `GRANT UPDATE` or `GRANT SELECT` to the app, relay or purge role outside §1.2 fails;
  - the probe migration of §4.2 is kept as a self-test that must report 6 findings.
- **SR-81** (Medium). Design §1.7 is incomplete. These S01 assertions must be **widened, not dropped**, and listed in §1.7:
  - `packages/persistence/tests/test_migrations_db.py`: `TENANT_TABLES` has 4 tables; `test_rls_catalog_is_compliant`; `test_app_role_privileges_are_narrow` and `EXPECTED_APP_PRIVS` use `has_table_privilege`, which **ignores column grants**, so after 0003 the outbox INSERT reads false and the five `goals` UPDATE columns are invisible; `test_upgrade_downgrade_upgrade_cycle` needs step A;
  - `tests/security/_db.py`: `S01_MINIMUM_TENANT_TABLES`.

  The S02 privilege test compares the full table and column grant set from `information_schema` (as `r5_privs.sql` does) with §1.2 exactly. The `audit_log` exception for S01-SEC-02, -03 and -07 is paired with positive tests: cross-tenant INSERT refused, INSERT without context refused, and the policy in the D-05 form.
- **M6** The product tests for the design's U rows N-16, N-17, N-24, N-25, N-39 and N-40, and for N-41 and N-42, are in my S02-SEC list (D-41) before the first S02 code PR.
- **M7** `audit_log` writes must not use `RETURNING` (42501, proven). The S01-shaped write now fails closed (23503), so migration and API ship in one change.
- **SR-82** (Low, residual, recorded). Row counts per table through `pg_stat_user_tables` and `reltuples`, and `EXPLAIN` estimates, are visible to every role. Add this to design §1.3. Revisit before any pilot with more than one real tenant.
- **SR-83** (Medium, accepted risk for local S02 only). One relay process holding the relay and app strings is equivalent to all tenants (proven). **It expires at the first non-local deployment.** By then the dispatcher runs as a separate process, or the owner has ruled on a separate design.

### 4.5 Owner questions, with my recommendation

| # | Question | Recommendation and why |
|---|---|---|
| OQ-1 | Does one permissive plus one restrictive policy (plus SR-79's) satisfy D-26's "one policy"? | Accept it, because only one policy grants access and the restrictive ones are proven load-bearing narrowers, while the alternative changes signed S01 policies. |
| OQ-2 | One process with relay and app strings? | Security reviewer: accepted for local S02 as SR-83, because S02 has synthetic data and no deployment; split it before the first non-local deployment. |
| OQ-3 | App role without SELECT on `audit_log`? | Security reviewer: yes, INSERT only, because nothing reads the audit in S02 and a compromised API then cannot read audit history; S01 tests are compensated as in SR-81. |
| OQ-4 | Give the purge SELECT (`id`, `expires_at`) for batches (amends D-37)? | No, because one statement is enough at S02 volumes and SELECT would let the purge role read every tenant's keys; revisit with measured volumes. |
| OQ-5 | The two owner-only policies inside 0003? | Security reviewer: accepted, because F4 is real (reproduced), the policies exist only inside one uncommitted transaction for the owner who could do this anyway, and the CHECK guard plus the leftover check prove the copy. |
| OQ-6 | Who may release a quarantined event? | Nobody in S02, enforced by SR-79's policy, because no ruled role can both change the row and write an audit record; a later release is an audited operator step. |
| OQ-7 | Deliver events of a suspended tenant? | Yes in S02, because the only effect is an inbox row; decide again before S03, when delivery starts real work. |
| OQ-9 | Two new passwords in the owner's `infra/local/.env`. | The owner adds them before the first build, because agents must not read or edit that file; the operator step refuses until they exist. |
| — | D-27 sections for `REVENUEOS_RELAY_DATABASE_URL` and `REVENUEOS_PURGE_DATABASE_URL` (design §1.6) | The owner appends them before 0003 is written, because D-27 (C2) makes that the owner's checkpoint. |
| — | "The S01 API cannot create goals on 0003": expand-then-contract instead? | Keep it in S02, because the FK is the only database-level guarantee that every event is in the ledger and the S01 API fails closed (23503, nothing stored); expand-then-contract becomes mandatory from the first non-local deployment. |

### 4.6 §3.6 points

- Points 1–6 and 9 are met. Evidence: column CHECKs with N-22 (from the design); the five `goals` columns and the app privileges (§4.2); `goal_requests` as the only key table; the suspended-tenant audit write; the audit table with no FK, INSERT only, RLS, and no relay read; 0 sequences; per-goal UNIQUE; the backfill proven; no `BYPASSRLS` and no `SECURITY DEFINER` in 0003. D-27 still needs the owner (§4.5).
- Point 7 (no `row_version` change without an event) cannot be enforced by grants. It rests on N-25 (M6).
- Point 8 (payload unchanged) is in the design (§3.4 step 2), but N-40 is still unproven (M6).

### 4.7 Not done

- No product code exists. Locking, the soak, crash points K1–K13 and plan timings are the designer's results; I did not re-run them.
- I did not review the command contract text again.
- I did not commit and did not create `S02_GATE.md`.
- This section issues SR-77 to SR-83. The next free finding ID is SR-84.

## 5. Final design re-check: four S02 design documents (2026-12-25)

**Files re-checked** (HEAD `513975c`). All four hashes equal the ones the coordinator gave.

| File | sha256 |
|---|---|
| `docs/architecture/S02_COMMAND_CONTRACT.md` (761 lines) | `bea273d26995d9bc4f6368cfff2557cb4de77c417ca01870a5b477a860793a3d` |
| `docs/architecture/S02_DB_RELAY_DESIGN.md` (927 lines) | `d83cbfcdd358131a6cd1a2209ca4f9cc86dbfe204981bda05c67a8db30a57f5b` |
| `docs/architecture/adr-011-human-approval-for-risk.md` | `148cf94ff090b3a0f842aba40cc2957644f0f8680347b6d6c4391cc581271f49` |
| `docs/architecture/adr-012-industry-packs.md` | `8be515cdd59a3106318de4facc2af311c287aa8e0592902d87856302851de887`, unchanged since §3 |

I kept no copies of the versions reviewed in §3 and §4. So I checked each fix by reading the current text, not by a diff. The 0003 scratch file is the exception: against my §4 copy it differs only by the SR-79 policy, the SR-77 `REVOKE` and the matching `DROP POLICY` (`diff`).

### 5.1 Verdict

**The design is accepted, and the five files are approved to commit once the four replacements of §5.4 are made.** They are text-only, and three of them only remove statements that this section makes stale.
- SR-71 to SR-74, SR-77 and SR-79 are fixed.
- SR-78 is met except part (c). That part stays **open** as SR-84 (§5.2). It is not closed.

### 5.2 OQ-11: suppressed events (SR-78 (c)), my answer

- **The designer is right.** No S02 role can find a tenant whose events were **all** marked published without delivery. The relay sees only unpublished rows, and the app role cannot list tenants.
- **The partial check is not enough on its own.** That is the relay's check of the tenants it knows, plus the operator step and the inspector in tests.
- **No role is widened.**
- **A narrower mechanism exists, and it prevents the suppression instead of detecting it.** The idea: a delivery receipt checked by the database. I proved it on my own throwaway container (`s02rev-4d8f40c4`, removed), as a schema change applied only there:
  ```sql
  ALTER TABLE outbox_events ADD COLUMN delivered_by text NULL;
  ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_published_needs_receipt
    CHECK ((published_at IS NULL) = (delivered_by IS NULL));
  ALTER TABLE outbox_events ADD CONSTRAINT outbox_events_receipt_fk
    FOREIGN KEY (tenant_id, delivered_by, id) REFERENCES consumer_inbox (tenant_id, consumer, event_id);
  GRANT SELECT (delivered_by), UPDATE (delivered_by) ON outbox_events TO revenueos_relay;
  ```
  Results, all as the relay role:

  | Case | Result |
  |---|---|
  | Publish without a receipt | `23514` |
  | Publish naming a receipt that does not exist | `23503 … Key is not present in table "consumer_inbox"` |
  | Publish after the app role committed the inbox row in that tenant | rowcount 1 |
  | Read `consumer_inbox` | still `42501` |

  The foreign key check runs as the table owner and is not limited by row security, so it works across tenants without giving the relay any read right.
- **Limits.**
  - It proves one consumer, which is all S02 has (`delivery_probe`). S03 needs a receipt per subscribed consumer.
  - The relay can still quarantine events, but every quarantine raises an alert.
  - The relay can learn whether an inbox row exists for an event it already knows: one bit, about metadata it already holds.
- **SR-84** (Medium, before code merges). Add this receipt to §1.2 (W becomes 9 columns), §2.2, the acknowledgement in §3.5, and N-42. N-42 then expects (b) to be refused by the database. Keep the operator and inspector checks as the second line. Until then SR-78 (c) is partly met and stays open.

### 5.3 Points 1 to 5

| # | Check | Result |
|---|---|---|
| — | SR-71 | Fixed: contract §8 rule 1 now uses my wording (the relay never drops, adds or rewrites a field), and §8 rule 3 says "must count". The DB design §3.4 step 2 agrees (`payload::text`). |
| — | SR-72 | Fixed: §1.3 rules 1–3. |
| — | SR-73 | Fixed: NEG-51 to NEG-59. NEG-53 records the mixed-token behaviour until SR-76 is ruled. |
| — | SR-74 | Fixed: ADR-011 item 3 reads "In S02 an agent sends no goal command … any change needs a new ADR and an owner ruling". The rollback plan now has my wording. |
| 2 | Body `goal_id` alternative for O2 | **The designer is right, and my §3.5 O2 entry was incomplete.** The idempotency replay (step 7) runs before the equality check (step 8). So goal 1's key and body sent to goal 2's path would replay goal 1's stored 200, unless the equality check is moved before step 7. Moving it is itself an amendment of the Q-71 order. So the alternative is *not* "no amendment". It trades a D-01 amendment for a Q-71 amendment plus a duplicated field. I still have no objection to this design with SR-72. |
| 2 | SR-72 rule 1 changes an S01 test | True. `test_request_fingerprint_binds_method_route_and_body` (`packages/contracts/tests/test_jcs_hashing.py` line 163) calls `/v1/goals/{goal_id}/commands` without a path, and would raise under rule 1. The contract §9 now lists it, with the right change: pass a path, and add a case that expects `ValueError`. The test's purpose (the route binds the fingerprint) is kept, so this widens it and does not weaken it. |
| 3 | Alignment edits in the contract | §6.1 (refusal audit in its own tenant transaction, written before the response, 503 `dependency_unavailable` if it fails) and §12 point 3 (logged and counted without request content) agree with each other and with DB design §2.8 points 3 and 5. **M1 is correct and more exact than my wording:** "compares principal and fingerprint", because `goal_requests` has no route column and the route is inside the fingerprint. |
| 4 | The documents agree; no invented rulings | They agree on the five-column `goals` grant, the shared key table, the ledger copy, the interrupted status (including pausing a `blocked` goal), the audit table and the 0.3.x consequences. Neither claims an owner ruling: the contract §11.1 and DB §7.1 both say "The owner has ruled on none of these". Accepted items are attributed to the reviewer (OQ-2, OQ-3, OQ-5, SR-75, SR-83), which is correct. **Gap in what the owner was asked:** the DB design also lists **OQ-4** (purge SELECT), **OQ-9** (two passwords) and the **two D-27 sections** as owner items. They are not among the nine questions sent. The D-27 sections must exist before 0003 is written. |
| 5 | Spot-check of the new SQL | See below. |

**Spot-check on my own throwaway container** `s02rev-4d8f40c4`:
- **Setup:** pinned 17.12 image, random port and passwords. I removed it afterwards, and `revenueos-local-postgres-1` was not touched. I used the designer's current 0003, `roles_after.sql` (step B) and `roles_check.sql` (step A check), all read in full before running.
- **SR-79:** I committed a quarantined row as the relay. Release, publish, reset attempts and change reason each give rowcount 0, both with no context and with context A. The row stays visible to the hold rule (1). The controls work: publish and fail with backoff on a waiting row give rowcount 1.
- **SR-77, step B:** with `goal_requests_purge_limit` altered to `+ interval '1 day'`, step B gives `step B refused: the two purge policies are missing or differ` and no grant is made (`has_table_privilege` = f). With the policies as designed it grants (t).
- **SR-77, downgrade:** afterwards the purge role has DELETE = f and there are 0 relay or purge policies. Purge DELETE with no context gives 42501, and with context A gives 42501.
- **SR-77, step A:** with the grant put back by hand, step A gives `step A refused: the purge role holds DELETE without its two policies`.
- Upgrading again plus step B works.

### 5.4 Exact replacements before commit

1. `S02_COMMAND_CONTRACT.md` line 3:
   - Replace: "Security review of 2026-12-25 (`docs/evidence/S02_SECURITY_REVIEW.md` §3): accepted once SR-71 to SR-73 are fixed; the fixes are in this text and wait for the re-check."
   - With: "Security review: `docs/evidence/S02_SECURITY_REVIEW.md` §3, re-checked in §5 (2026-12-25): design accepted; SR-71 to SR-74 are fixed."
2. `S02_COMMAND_CONTRACT.md` §9, row "0.3.x **API** on schema 0003":
   - Replace: "The security reviewer is judging whether an expand-then-contract migration should avoid this"
   - With: "The security reviewer recommends keeping this in S02 (review §4.5); owner decision pending (`S02_DB_RELAY_DESIGN.md` OQ-10)"
3. `S02_DB_RELAY_DESIGN.md` line 4:
   - Replace: "role design approved after the listed changes. SR-77 to SR-79 are now in this text and wait for the re-check. One part of SR-78 cannot be met fully with the S02 roles (F7)."
   - With: "role design approved after the listed changes; re-checked in §5: SR-77 and SR-79 are fixed, and SR-78 is met except part (c), which stays open as SR-84 (F7, OQ-11)."
4. `S02_DB_RELAY_DESIGN.md` §7.3, the OQ-11 row:
   - Replace the row with: "| OQ-11 | SR-78 (c) cannot be complete with the S02 roles (F7, §3.8). | Answered by the security reviewer (review §5.2): the partial check is not enough on its own, and no role is widened. Before code merges, add the delivery receipt of SR-84 (column `delivered_by`, a CHECK, and a foreign key to `consumer_inbox`), so that the relay cannot mark an event published without a committed inbox row. The operator and inspector checks stay as the second line. SR-78 (c) stays open until then | Security reviewer; the owner only if a role must be widened |"

### 5.5 Commit scope, if the replacements are made

- `docs/architecture/S02_COMMAND_CONTRACT.md`
- `docs/architecture/S02_DB_RELAY_DESIGN.md`
- `docs/architecture/adr-011-human-approval-for-risk.md`
- `docs/architecture/adr-012-industry-packs.md`
- `docs/evidence/S02_SECURITY_REVIEW.md`

Stage them by name. After the replacements, the hashes of the two design documents will differ from §5's table. Only the four replacements may account for that.

This section issues SR-84. The next free finding ID is SR-85. Command results follow in §5.6.

### 5.6 Command results

Both commands ran in parallel, after §5.1 to §5.5 were written:
- `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` → `404 passed in 23.18s`, exit 0.
- `make scan-secrets` → `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`, exit 0. No secret values were printed.

I did not commit, did not create `S02_GATE.md`, and did not touch `infra/local/.env`.

## 6. Pre-commit review: S02-ratified §4 (D-43 … D-51) and ADR_QUESTIONS Q-153 … Q-171 (2026-12-25)

Reviewed: the uncommitted appended §4 of `docs/decisions/S02-ratified.md` (21 added lines) and the uncommitted appended section of `docs/architecture/ADR_QUESTIONS.md` (30 added lines), both on top of HEAD `d9d6674`, from `git diff`. Nothing above either appended section is changed (diff shows additions only). Compared with: the owner's wording as the orchestrator reported it (nine answers, "Use all nine"), contract §1.3, §2, §3, §4.2 and §11, DB design §1 and §7, `adr-011` and `adr-012` open questions, S01-ratified D-01 and §8 (Q-9 row, §8.2, §8.7), and this file §1.4, §3 to §5. Reading only; no container, no code run. I did not edit either file.

### 6.1 Verdict

**Approved to commit after the two required wording changes W1 and W2 (§6.3).** Every ruling matches the number the owner answered, every amendment the orchestrator flagged (1, 2, 5) is marked as such, and the question register maps every open design question once, with correct sources. W1 and W2 stop two rulings from reading wider than the words the owner saw. W3 to W7 and A2 are recommended.

### 6.2 Per ruling

| ID | Owner saw | Check | Result |
|---|---|---|---|
| D-43 | check permission a second time once the command is known; small change to the approved order: yes | Placement "after the 422 parse and before the idempotency lookup" = contract §4.2 step 6a. Amendment marked; references Q-71, S01-ratified §8 "Q-9" row and §8.2 exist and are the right ones. D-04's kept property (tenant status 403 before any idempotency lookup) still holds: step 4 is unchanged. S01 routes unchanged. | Match |
| D-44 | tie each key to one goal; small change to the approved key rule: yes | Amends D-01 (method + route + body hash), marked. "Fingerprints of `POST /v1/goals` are unchanged" is true: contract §1.3 adds `path` only for templates with parameters, and the S01 golden vector was re-checked unchanged (contract §13, my §3.2). The three SR-72 rules are not named: W5. | Match |
| D-45 | paused and cancelled in S02, resume not until S03, resume tested with made-up goals only: yes | Same as contract O3 default, including "the gate evidence says so". | Match |
| D-46 | resume sent to a goal already running: refuse | `running` matches. **`planning` is not in the owner's words.** It was in the question (O4, Q-157), and refusing it is what contract §2.3 rule 6 does for every status that is not `paused`, so the outcome is the safest restrictive reading. But the record presents it as part of the owner's ruling: W1. | Match for `running`; `planning` must be marked as the design default |
| D-47 | a login marked as both agent and human: refuse everywhere; changes S01 behaviour | Matches SR-76 as I recommended it; S01 change marked. It does not say at which step, with which answer, or what "human role" means; the designs must state that (W4). | Match |
| D-48 | rules that only restrict the delivery login further: allowed | The owner's words are about the delivery (relay) login. The ruling's second sentence reads as general. The purge pair (`goal_requests_purge` plus `_limit`) rests on D-37's default and my approval (§4.1), not on this ruling: W2. Restrictive policies combine with AND, so they can only narrow; that claim is sound. | Match for the relay; scope must be stated |
| D-49 | who can release a set-aside event: nobody in S02 | Matches OQ-6. Enforcement is also by grant for the app role (no UPDATE on `outbox_events`, DB design §1.2): W7. Proven for the relay in §5 (SR-79). | Match |
| D-50 | deliver events of a suspended company: yes in S02, decide again before S03 | Matches OQ-7; Q-161 records "open again before S03". | Match |
| D-51 | the S01 API cannot create goals on the new database, update both together: yes while local | Matches OQ-10. "Only while everything runs locally" carries the design's expand-then-contract condition for the first non-local deployment. | Match |

Source line: the orchestrator's framing ("numbers 1 and 2 slightly change earlier rules and number 5 changes S01 behaviour") matches what was reported to me. No ruling claims more owner text than "Use all nine" plus the per-number wording, except W1 and W2.

Register (Q-153 … Q-171): 19 rows, consecutive, none reused; next free Q-172. Q-153 is my §1.4 R3, with a restrictive default. Labels map correctly: contract 3 = O1 = Q-154, 4 = O2 = Q-155, 1 = O3 = Q-156, 2 = O4 = Q-157, SR-76 = Q-158; OQ-1, 6, 7, 10 = Q-159 … Q-162. The two questions the owner was **not** asked (my §5 gap) are now handled: OQ-4 is Q-163, open with default "no"; OQ-9 is called an owner action; the D-27 sections are in the record's footer. The `adr-011` and `adr-012` questions are quoted correctly. Contract questions 7 and 8, which I answered in §3.2, are missing from the "need no ID" line: A2.

### 6.3 Wording changes (exact text)

Required:

- **W1** `S02-ratified.md` §4, D-46 row. Replace "The same holds for a goal in `planning`." with "The owner's words named `running` only. A goal in `planning` (also asked in Q-157) is refused as well, as the design default (contract §2.3 rule 6, the restrictive reading), until the owner rules otherwise."
  - **A1**, same change in `ADR_QUESTIONS.md`, Q-157 status. Replace "Resolved D-46: refused" with "Resolved D-46: refused for `running`; `planning` refused as the design default"
- **W2** `S02-ratified.md` §4, D-48 row. Append: "This ruling concerns the relay role of D-26. The purge role's pair of policies rests on D-37's default and the security reviewer's approval (review §4.1), not on this ruling."

Recommended:

- **W3** `S02-ratified.md` §4, after the "Appended 2026-12-25 …" line, add: "- **Status:** D-43 … D-51 **RATIFIED**. Each can be changed later by the owner in an appended, dated section." (Line 3 of the record names D-26 … D-42 only and is frozen.)
- **W4** D-47 row, append: "It is refused before any data is read, with one identical answer on every route; the designs name the step and code and define which roles count as human."
- **W5** D-44 row, after "is refused", insert ", under the three rules of SR-72 (contract §1.3)".
- **W6** Footer. Replace the whole "Not yet done …" paragraph with: "Not yet done, and needed from the owner: the dated section that names the two new connection strings (D-27), written from the final text of `S02_DB_RELAY_DESIGN.md` §1.6 (the SR-84 receipt changes the relay's column list), and the two new passwords in `infra/local/.env` (DB design OQ-9). Migration 0003 is not written before both exist."
- **W7** D-49 row. Replace "The database enforces this for the relay role." with "The database enforces this for the relay role (policy `outbox_events_relay_no_release`) and for the app role (no UPDATE on `outbox_events`)."
- **A2** `ADR_QUESTIONS.md`, the "Security-reviewer answers need no ID" line. After "OQ-11 (review §5.2, SR-84)" insert "; contract questions 7 and 8 (review §3.2)".

### 6.4 Consequences for the designs (for the designers, not these files)

- Both designs still say "Owner decision pending" for O1 to O4, SR-76, OQ-1, OQ-6, OQ-7 and OQ-10. They must cite D-43 … D-51, and mark `planning` under D-46 as the design default.
- D-47 changes contract §3 (the `[business_owner, agent]` event read and NEG-53) and S01 goal routes; the S01 tests that combine roles are widened, never dropped. This is carried into `docs/security/S02_SECURITY_TEST_LIST.md`.

This section issues no finding. The next free finding ID stays **SR-85**. Nothing was committed.

## 7. S02 security test list; review of contract §3.1 (D-47) and the SR-84 DB design; commit verdict (2026-12-25)

**Files reviewed** (working tree on HEAD `d9d6674`). The two design hashes equal the ones the coordinator gave.

| File | sha256 (prefix) | State |
|---|---|---|
| `docs/architecture/S02_COMMAND_CONTRACT.md` | `99c252a8f330fef6` | modified |
| `docs/architecture/S02_DB_RELAY_DESIGN.md` | `7fab4d72d1e5c265` | modified |
| `docs/decisions/S02-ratified.md` | `2ab74d7e26e64ce9` | modified (§4, with W1 to W7 applied) |
| `docs/architecture/ADR_QUESTIONS.md` | `4595e7d784c0841e` | modified (Q-153 … Q-171, A1 and A2 applied) |
| `docs/security/S02_SECURITY_TEST_LIST.md` | `7d3b073b8d07be57` | new; written by me (D-07, D-41, M5, M6) |

### 7.1 Verdict

- **Test list:** written. Rows S02-SEC-01 … -62: 57 S02 rows and 5 deferred. 7 rows are **DEPENDS** (19, 20, 30 in its fixture part, 31, 32, 51, 54), on the D-27 section, the fixture mechanism, the SR-85 limit and the relay log allowlist. M5 and M6 are met.
- **Contract §3.1 (D-47):** accepted. Two text replacements (X1, X2) make the contract match W1.
- **DB design (SR-84):** accepted. The receipt and the new downgrade guards are proven on my container (§7.3). SR-78 (c) is fixed in the design; it closes when S02-SEC-06 (N-42) passes as a product test. New findings: **SR-85** (Low, held-back events, §7.4) and **SR-86** (Low, the receipt constraints are not pinned). Both are before code merge; neither blocks design acceptance. One text replacement (Y1).
- **§6 deviations:** both confirmed.
  - W4: the prefix "Design default, not the owner's words:" is better than my text.
  - W6: I agree. Migration 0003 is code and needs no password, and throwaway and gate stacks generate their own. Operator step A refuses until the passwords exist (OQ-9), so no unsafe state is possible in between.
- **Commit:** approved for the whole working tree once X1, X2 and Y1 are made (§7.6).

### 7.2 Contract §3.1 (D-47): the designer's choices

| Choice | Judgement |
|---|---|
| Refused at step 3, as the verifier's last check, before the tenant is read | **Accepted.** It is my SR-76 preference. One place covers every route, including later ones. It runs before the database, so it adds no tenant or goal oracle. A suspended tenant gets the same 401, which says nothing new. |
| The same 401 as a bad signature | **Accepted.** This is the S01-SEC-35 property. `[agent]` alone stays 403 at step 4, as in S01. |
| Reason only in the access log; no audit record | **Accepted.** A token that names no single kind of actor has no principal that an audit record could truthfully name, and S01 token failures are log-only. **Recommended (R):** a validly signed mixed token means an issuer fault, so count `auth_reason` values in a metric without identifiers, so that a burst is visible. |
| Human roles = `business_owner`, `enterprise_supervisor`, `security_compliance`, `platform_sre`; exact names; a classification test | **Accepted.** The S02-SEC-24 test prevents an unclassified role from getting past the check. |
| "No existing test asserts the old behaviour" | **Confirmed** by `grep -rn '"agent"'` over `tests`, `apps` and `packages`. The only token with `agent` is `tests/security/test_authz.py:30` (`["agent"]` alone). The other hits are contract and lifecycle constants, not tokens. |

**Required text changes** (they make the contract say what W1 now says in the record):
- **X1**, contract §2.3 rule 6.
  - Replace: "Ruled by D-46: resume of a `running` or `planning` goal is refused and is not a quiet success under D-34. The other statuses follow the same rule in this design."
  - With: "Ruled by D-46 for `running`: refused, not a quiet success under D-34. `planning` and every other status that is not `paused` are refused as the design default, which D-46 records."
- **X2**, contract §11.1, the D-46 row, Rule column.
  - Replace: "Resume of a `running` or `planning` goal is refused"
  - With: "Resume of a `running` goal is refused; `planning` is refused as the design default"

The contract's status line (line 3) still says "§3.1 … has not been security-reviewed". After this section, it may say: "re-checked in §5 and §7: design accepted, §3.1 (D-47) included". Recommended; it is not a blocker, because the line is true as of the moment it was written.

### 7.3 Spot-check on my own throwaway container (SR-84 and the downgrade guards)

I used my own container `s02rev-106a334c`: pinned image `postgres:17.12-bookworm@sha256:1eff563f…`, a random loopback port, random passwords and the repository's `infra/local/db/init`. It was removed afterwards, and `state.env` was deleted. I did not touch `revenueos-local-postgres-1`.

Set-up: migrations 0001 and 0002, then the S01-shaped seed of tenants A, B and S, then my step A, then the designer's current scratch 0003, then step B. The 0003 file is `/tmp/claude-0/s/832309527989/scratchpad/s02db/migrations/versions/0003_s02_events.py`, sha256 prefix `0206382e6e96f4ed`, copied unchanged. Against my §5 copy, its diff is only the `delivered_by` column, the two receipt constraints, the two new downgrade guards and the matching DROPs. My copy of step B is byte-equal to the designer's `roles_after.sql`. The probe scripts are `r11_receipt.py` and `r12_bound.py`, and the output files are `out_r11.txt` and `out_r12.txt`, all in `/tmp/claude-0/s/832309527989/scratchpad/s02review/db/`.

All cases ran as the relay role unless the row says otherwise. Every write was rolled back unless the row says "committed".

| Case | Result |
|---|---|
| Publish without a receipt | `23514 … outbox_events_published_needs_receipt` |
| Receipt on a row left unpublished | `23514` |
| Invented receipt (`delivery_probe`, no inbox row); the same with context A; an unknown consumer; `Delivery_probe` | `23503 … outbox_events_receipt_fk`, each. DETAIL "Key is not present in table consumer_inbox", **with no key values** |
| Inbox row inserted by the app role, **not committed** (`lock_timeout` 3 s) | `23503`, without waiting |
| **Another tenant's inbox row**: B's committed row for B's own event; publish A's event, with no context and with context B | `23503` both times |
| App role in context B inserts an inbox row (B, `delivery_probe`, A's event) | `23503 … consumer_inbox … not present in table domain_events` |
| Move A's event to tenant B; give A's row the id of B's event | `42501` both times (no grant on `tenant_id` or `id`) |
| Controls: publish B's event with B's receipt; publish A's event after the app role committed A's inbox row | rowcount 1, each |
| Relay SELECT on `consumer_inbox`, with no context and with context A | `42501` both times. `count(delivered_by)` on waiting rows (granted): 0 |
| Hold back (the designer's point): `next_attempt_at = 'infinity'`, `= now() + 100 years`, quarantine | rowcount 1, each. The designer is right |
| Downgrade with committed inbox rows | `check constraint "m0003_down_inbox_empty" … is violated`; still at `0003_s02_events (head)` |
| Inbox emptied (superuser, throwaway only); one event quarantined by the relay (committed); downgrade | `check constraint "m0003_down_no_quarantine" … is violated`; still at head |
| Quarantine cleared (superuser); downgrade | `0002_paused_budget`. Purge DELETE `f`, relay column privileges 0, role-bound policies 0, `delivered_by` column 0 |
| Upgrade again, then step B | head; step B granted |

### 7.4 Held-back events: the designer's question, answered (SR-85)

**Finding.** The relay role can hold back any waiting event of any tenant without a trace in the database: it can set `next_attempt_at` to `infinity` or to a far date, or it can quarantine the event (proven above). Only the operator check, or the inspector in tests, would find it, and that check has no waiting-time limit yet.

**Judgement.** This is a liveness gap, not an integrity gap. A relay that simply stops running holds back every event too, so no schema rule can force a taken-over relay to deliver. What matters is that nothing is lost and nothing is falsely marked delivered, and the receipt (SR-84) and the ledger guarantee both. So:

1. **A limit in the operator check is required.** The operator check and the inspector check report two kinds of event:
   - every quarantined event, whatever its age;
   - every waiting event with `occurred_at` older than a **set** limit.

   The limit must be at least `max_attempts × (lease + backoff_cap)`, which is 8 × (60 s + 300 s) = 48 minutes with the §3.1 values. I recommend **1 hour**. The relay refuses to start if its settings make that bound larger than the configured limit. The check runs before gate evidence is taken, and its output with 0 findings goes into `S02_GATE.md` (test list §7 rule 8, S02-SEC-51).
2. **A finite bound in the schema is recommended, not required.** I proved it on my container: a fourth relay policy, `RESTRICTIVE FOR UPDATE … USING (true) WITH CHECK (next_attempt_at <= now() + interval '300 seconds')`.
   - `infinity` and `now() + 1 day`: `42501`.
   - A failure with the capped wait (`now() + 300 s`), a claim, and a quarantine: rowcount 1 each.

   It turns a single far-future write into one that needs a relay working continuously, and it stops a bug from parking an event for good. D-48 allows it, because it only restricts. Its cost: `backoff_cap` is then fixed in the policy text, so changing the cap needs a migration. A `CHECK` on `now()` is not suitable, because a CHECK must not depend on the current time. If the bound is adopted, it joins the PINNED list and the SR-80 allowlist.
3. **Accepted residual, for local S02 only.** A taken-over relay can delay delivery between two operator checks. In S02, delivery only writes an inbox row (D-33, D-50), so a delay has no business effect. **This expires before S03**: by then a monitor outside the relay process must alert on held events (S02-SEC-62).

**SR-85** (Low). Items 1 and 3 must be in the DB design **before code merges**. Item 2 is the designer's choice. It does **not** block design acceptance.

**SR-86** (Low, before code merge). The receipt constraints are the only control for SR-78 (c). Neither the catalog pin (§1.4 point 2, N-16) nor the SR-80 scan covers constraints. A later migration could therefore drop them, and only the relay's own startup check would notice. Exact text:
- DB design §1.4 point 2. After "and the role attributes", insert ", and the two receipt constraints of §2.2, present and validated (SR-86)".
- DB design §9.2, the SR-80 row.
  - Replace: "with the reviewer's probe migration as a self-test that gives 6 findings."
  - With: "with the reviewer's probe migration as a self-test that gives 8 findings: the six of review §4.2, plus dropping either receipt constraint outside the 0003 downgrade (SR-86)."

These can be applied now or carried as conditions. Test rows S02-SEC-01 and -56 already require them.

**Required before commit:**
- **Y1**, DB design line 4.
  - Replace: "SR-84 (the delivery receipt, for SR-78 (c)) is now in this text and waits for the re-check."
  - With: "re-checked in §7: SR-84 (the delivery receipt) is fixed in this text and proven; SR-78 (c) closes when product test N-42 (S02-SEC-06) passes. New conditions SR-85 and SR-86 (review §7.4)."

### 7.5 §1.6 confirmed: text for the owner's D-27 section

The counts are correct. In the 0003 scratch file, `RELAY_READ` has 15 columns and `RELAY_WRITE` has 9, equal to §1.2. These rows can be pasted as they are:

| Name | Role | May be given to | Limits |
|---|---|---|---|
| `REVENUEOS_RELAY_DATABASE_URL` | `revenueos_relay` | The relay process only | SELECT on 15 columns and UPDATE on 9 columns of `outbox_events` (`S02_DB_RELAY_DESIGN.md` §1.2), on unpublished rows only. Quarantined rows are read-only. An event can be marked published only with a delivery receipt that names a committed inbox row. No INSERT or DELETE, and nothing on any other table. At most 5 connections. |
| `REVENUEOS_PURGE_DATABASE_URL` | `revenueos_purge` | The purge command only | DELETE of expired `goal_requests` rows only. The DELETE is granted by operator step B after migration 0003, never by a migration. No SELECT, INSERT or UPDATE on any table. At most 1 connection. |

The section should also restate two things from §1.6: the three existing strings keep their names and limits, and the relay process also receives `REVENUEOS_APP_DATABASE_URL` for the dispatcher (accepted risk SR-83, local S02 only).

### 7.6 Commit verdict and scope

**Approved to commit once X1, X2 and Y1 are made.** All three are text only. The SR-86 insertions and the status-line update of §7.2 are optional. Stage these files by name:

- `docs/architecture/ADR_QUESTIONS.md`
- `docs/architecture/S02_COMMAND_CONTRACT.md`
- `docs/architecture/S02_DB_RELAY_DESIGN.md`
- `docs/decisions/S02-ratified.md`
- `docs/evidence/S02_SECURITY_REVIEW.md`
- `docs/security/S02_SECURITY_TEST_LIST.md`

After X1, X2 and Y1, the two design hashes will differ from §7's table. Only those replacements, plus any of the optional ones, may account for the difference.

Still open, outside this commit:
- the owner's D-27 section (§7.5), which must exist before 0003 is written;
- the passwords (OQ-9), needed before the new roles are used in the owner's local set-up;
- SR-85 items 1 and 3, and SR-86, before code merges.

This section issues SR-85 and SR-86. **The next free finding ID is SR-87.** I did not commit, did not create `S02_GATE.md`, and did not touch `infra/local/.env`. Command results follow in §7.7.

### 7.7 Command results

Both commands ran in parallel, after §7.1 to §7.6 and the test list were written:
- `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` → `404 passed in 23.53s`, exit 0.
- `make scan-secrets` → `secret-scan: PASS (working tree clean; history: no finding outside the 12 baselined fingerprints)`, exit 0. No secret values were printed.

## 8. Pre-commit review of ticket S02-T3: record guards (D-40), 2026-12-25

Scope, as assigned: `docs/process/FROZEN.toml`, `docs/process/README.md`, `tests/ci/check_frozen_records.py`, `tests/ci/check_question_ids.py`, `tests/ci/test_records_guard.py`, and the `static` job change in `.github/workflows/ci.yml`. Other uncommitted files in the tree were not reviewed. The reviewer wrote no implementation or test code; the tampering script below is a reviewer's probe in the scratchpad and is not part of the repository.

### 8.1 Verdict

**Approved to commit once R1 (SR-88) is made** and the commands of §8.8 are run again. **SR-87 is an owner action that must be done before pull request 1 is merged to `main`.** SR-89 and SR-90 are recommended and do not block.

### 8.2 The manifest against S01-ratified §8.6 to §8.11, S01 review §10.1 and D-40

| Check | Result |
|---|---|
| Every entry against committed content | All 56 entries checked by a script against `git show <commit>:<path>`, `HEAD` and `origin/main`. Frozen: the sha256 matches at the named commit and at `HEAD`. Append-only: `bytes` and `sha256` match the whole file at the named commit, which is the file's last commit. 0 mismatches. |
| §8.6 classes | Ratified decisions (S01-ratified, S02-ratified: append-only), signed gates (S00_GATE at `87036fa`, S01_GATE at `212312c`: frozen), issued reviews (S00_REVIEW frozen; S01 and S02 security reviews append-only), evidence logs (the three `s01_*` directories closed, every file frozen), S00 deliverables (ADR-001 to 008, C4, MIGRATION, DEPLOYMENT_PROFILES, GLOSSARY, PRODUCT_CHARTER, UX_CONTRACT, wireframes, the four S00 security documents, S00_EXECUTION_PLAN). Every tracked file under `docs/evidence/` and `docs/decisions/` is listed. |
| §8.8 | `S01_TEST_PLAN.md` frozen at `a9174c9`, its last commit, which is an ancestor of the signature `212312c`. Correct. |
| §8.9 | The root `README.md` is a living document and is not listed. Correct. |
| §10.1 | Same classes as my S01 classification, plus ADR_QUESTIONS (see §8.6). `docs/contracts/**`, `A07_RLS_DESIGN.md`, `API_DESIGN.md` and `S01_SECURITY_TEST_LIST.md` are not listed, as in §10.1. |
| D-40 | The manifest adds to §8.6 and does not narrow it; README and the file header repeat the D-40 sentence. Nothing frozen wrongly, nothing missing. |

### 8.3 Tampering tests of `check_frozen_records.py` (my own, in throwaway git copies)

Each case ran `check_frozen_records.py --root <copy> --require-base` on a copy holding the tracked `docs/**`, `AGENTS.md`, `README.md` and the manifest, with `origin/main` set to the first commit.

| Case | Exit | Judgement |
|---|---|---|
| Untouched copy | 0 | control |
| Frozen record replaced by a symlink to an identical copy | 1 | refused |
| Frozen record converted to CRLF | 1 | refused |
| First 5 lines of an append-only prefix converted to CRLF | 1 | refused |
| New file in a new hidden subdirectory of a closed directory | 1 | refused |
| New symlink in a closed directory | 1 | refused |
| Entry removed and record edited in one commit, base has the manifest | 1 | refused |
| Text appended after the prefix with CRLF endings | 0 | correct: appended text is free |
| `chmod +x` on a frozen record | 0 | **not noticed** (SR-89) |
| `docs/evidence` replaced by a symlink to an identical copy | 0 | **not noticed** (SR-89); the content is still checked through the link |
| Entry removed and record edited in one commit, **base without a manifest** | 0, NOTICE | **not refused** (SR-88) |

The implementer's own suite also covers: edit in the middle, inserted line, truncation, rename, append to a frozen record, appended text extending the last line, entry removed, closed directory removed, prefix lowered, record and hash changed together, frozen loosened to append-only, base missing (exit 2 with `--require-base`), and unusable manifests. `test_records_guard.py`: 32 passed.

### 8.4 `check_question_ids.py`: false negatives and false alarms

| Case | Exit | Judgement |
|---|---|---|
| Repository as it is | 0 | 171 registered, highest Q-171, 347 files scanned |
| Unregistered ID in lower case, or zero-padded | 1 | caught |
| Middle register row removed | 1 | caught (and the register is append-only in the manifest) |
| Aliases (`Q-71 (Q-9)`, `ADR-Q7`) | 0 | no false alarm |
| Unregistered ID written with U+2011 (non-breaking hyphen) | 0 | **missed** (SR-90) |
| Register jumps from Q-171 to a number far above it, with a matching "next free ID" note (the test numbers are not written here, because they would trip this check) | 0 | **missed** (SR-90): a gap is accepted |
| Unregistered ID in a file with a NUL byte | 0 | skipped as binary; accepted |

No false alarm was found in the 347 tracked text files.

### 8.5 The `ci.yml` change

No job is renamed: `static` keeps "lint, typecheck, pin-check, CI rows" and `gate-s01` is untouched, so the required check of §8.11 is unchanged. `defaults.run.shell: bash` makes GitHub run each step with `-e -o pipefail`, so the first failing command fails the step. There is no `continue-on-error`. `persist-credentials: false` is kept, so `fetch-depth: 0` adds history but no token. No existing step is changed or weakened. However, the new step sits in a job that is **not** required (SR-87).

### 8.6 Points the implementer reported as ambiguous

| Point | Decision |
|---|---|
| `DEPLOYMENT_PROFILES.md` frozen | **Agree.** It is the restrictive default of §10.1. S02 roles are documented in the S02 design; a later profile change needs an owner ruling and a new document. |
| Signed gates fully frozen | **Agree.** A signature closes the gate. Notes after signing go into the decision record or a new evidence file. |
| `ADR_QUESTIONS.md` append-only | **Agree.** Since the one acknowledged SR-24 edit (`98d0a8a`), every commit to it has been a pure append (checked: `a2e8fb7`, `b3a77b9`, `b225beb`, `c078d90`, `513975c`, `2239e8f`). The §8.6 mapping table grows by appended sections. |
| `docs/specs/**`, `AGENTS.md` not listed | **Agree.** They are inputs and policy, not a §8.6 class; the owner may revise them. Recommended: protect them by code-owner review (R3). |
| ADR-009 to 012 not listed | **Agree.** Their status is "Proposed". Each must be added as frozen in the commit that records the owner's acceptance. |
| `S02_SECURITY_TEST_LIST.md` not listed | **Agree.** It is a living list, like the S01 list in §10.1. |
| Removed entries only noticed before the merge | **Acceptable for the S02-T3 commit itself only**, because that commit introduces the manifest and is reviewed here. It is **not acceptable for the rest of this branch**: every later commit would also be compared with nothing (SR-88). |

### 8.7 Findings

| ID | Severity | Finding | Required action |
|---|---|---|---|
| **SR-87** | Medium | The base comparison runs only in `static`, and `protect-main` requires only the `gate-s01` check (§8.11). `gate-s01` runs `tests/ci` through pytest on a shallow checkout. By reading the workflow (not run on GitHub), that gives no `origin/main`, so the base comparison is a NOTICE there. A pull request that changes a frozen record and its hash together is refused only by a check that does not block the merge. | **Owner action before pull request 1 is merged:** add the reported name `lint, typecheck, pin-check, CI rows` (GitHub Actions) as a required check in `protect-main`, and record it in a dated owner section. No job is renamed. |
| **SR-88** | Medium | When the merge base has no manifest, the base comparison is skipped. That holds for every commit on this branch until the merge. Removing an entry and editing its record in one later commit passes with exit 0 (§8.3). | **R1, required before commit:** if the base has no manifest, compare with the oldest commit on `HEAD` that added it (`git log --diff-filter=A --format=%H -- docs/process/FROZEN.toml`, last line), and print that commit as the base. Keep the NOTICE only while the manifest is not yet committed. Add one negative test: a base without a manifest, a commit adding it, then a commit that removes an entry and edits its record, which must fail. |
| **SR-89** | Low | Mode changes are not checked, and a symlink in a parent directory is followed. No content can be changed this way, but the structure changes quietly. | **R2, recommended:** require git mode `100644` for every listed path (`git ls-files -s`), and refuse a record if any component of its path below the root is a symlink. Add one test for each. |
| **SR-90** | Low | A gap in the register is accepted, and IDs written with a Unicode hyphen are not read. | **R4, recommended:** require the registered set to be exactly Q-01 to the highest ID (true today), and read U+2010 to U+2015 and U+2212 as `-` before matching. Add one test for each. |

R3, recommended: add `/docs/process/`, `/tests/ci/check_frozen_records.py`, `/tests/ci/check_question_ids.py`, `/tests/ci/test_records_guard.py`, `/AGENTS.md` and `/docs/specs/` to `.github/CODEOWNERS`. This only takes effect if the owner turns on code-owner review.

After this section is committed, the prefix of this file in the manifest must be moved forward by the README procedure, using committed content.

### 8.8 Commands

Every result here comes from output I saw in this session.

| Command | Result |
|---|---|
| `tests/.venv/bin/python -I tests/ci/check_frozen_records.py` (real tree, before this section) | exit 0, 56 records, 0 findings, NOTICE: no manifest at base `4b242b7bd3f8` |
| `tests/.venv/bin/python -I tests/ci/check_question_ids.py` | exit 0, 171 registered, 0 findings |
| `tests/.venv/bin/pytest tests/ci/test_records_guard.py -q -p no:cacheprovider` | 32 passed in 10.25s |
| Reviewer tampering script `tamper8.sh` (scratchpad; throwaway copies) | results as in §8.3 and §8.4 |
| Guard, `tests/ci` and `make scan-secrets` after appending this section | see §8.9 |

### 8.9 Commands after appending this section

| Command | Result |
|---|---|
| `check_frozen_records.py` (real tree, with §8 appended) | exit 0, 56 records, 0 findings, NOTICE about the base as before. The append passes the guard. |
| `check_question_ids.py` | The first run gave 2 findings in this section: I had written the two test numbers of the §8.4 gap case. I reworded that row before issuing; the run after it gave exit 0, 171 registered, 0 findings. |
| `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` | 1 failed, 469 passed in 33.43s. The failure is `test_ci_checks.py::test_sec21_positive_control_has_no_false_positive`: "POLICY NOT REVIEWED" from `check_migrations.py`. That file and `test_ci_checks.py` are modified by a running ticket outside this scope. The failure does not come from S02-T3; it must be green before that ticket is committed. All 32 tests in `test_records_guard.py` passed. |
| `make scan-secrets` | PASS, exit 0 (working tree clean; history: no finding outside the 12 baselined fingerprints). No secret values were printed. |

## 9. Pre-commit review of ticket S02-T1: contracts 0.4.0, 2026-12-25

Scope: the uncommitted changes in `packages/contracts/**`, `docs/contracts/**` and `tests/contract/**`, plus the `uv.lock` line `revenueos-contracts` 0.3.2 → 0.4.0. Nothing else in that diff. Checked against `S02_COMMAND_CONTRACT.md` (sha256 prefix `0a1f6e2fdd419693`, commit `2239e8f`), D-26 to D-51, SR-71 to SR-73 and M1 to M3. The probes are mine, in the scratchpad, with synthetic values; I wrote no product or test code.

**Reviewed versions** (sha256, first 12 hex digits; 61 files in total, list kept in the scratchpad as `t1/hashes.txt`):

| File | sha256 |
|---|---|
| `commands.py` | `61e5468631c0` |
| `audit.py` | `f415e92d2684` |
| `event_page.py` | `51e3eee6a4a3` |
| `events.py` | `f4ecd1557706` |
| `errors.py` | `9bae0f0305e1` |
| `hashing.py` | `735ccfa51e95` |
| `validation.py` | `f38d6d1b4b70` |
| `columns.py` | `3a11210c4432` |
| `__init__.py` | `adfa46e1200e` |
| `tests/contract/test_contracts_s01.py` | `649ebbb7e83d` |
| `tests/contract/test_contracts_s02.py` | `45b0dbbca1b7` |
| `uv.lock` | `54830ecd6fe9` |

If S02-T4 changes any of them, this review does not cover the new version.

### 9.1 Verdict

**Approved to commit once two small changes are made:** SR-92 (required), and one of the two options of SR-91. Nothing else blocks.

### 9.2 Probe results

| Point | Result |
|---|---|
| 30-cell decision function | All 30 cells match §2.1. Every applied cell is an allowed pair in `GOAL_TRANSITIONS`, raises `row_version` by one and names the right event. Pause stores the interrupted status; resume and cancel clear it. *No change* and refused cells keep the version, write no event and leave the column alone. A stale version, one too low or one too high, gives `version_conflict` in all 30 cells, including the two *no change* cells and closed goals. §2.2 matches: `planning` and `running` resume; `accepted`, `awaiting_approval` and `blocked` give `interrupted_status_not_resumable`. `paused_budget` gives `paused_budget_pause_refused`, `paused_budget_resume_unavailable` at 1 day, `auto_cancel_due` at 7 and 8 days, and cancel is applied. 0 mismatches. |
| Corrupt stored status | I tried 15 corrupt values: `None`, empty, `Planning`, `RUNNING`, `failed`, `cancelled`, `completed`, `paused`, `paused_budget`, one with a space in front, one with a trailing newline, `5`, `True`, bytes and a list. Each was tried with `paused` and `paused_budget`, all three commands, and 1 and 8 days. The result is always the alert. Resume is always refused with `invalid_previous_state`, and cancel is always applied, so no goal is stuck. A corrupt *current* status, a version below 1 or a bool, a float version, `Pause`, and a missing or naive `status_entered_at` for `paused_budget` each raise `ValueError`, which is fail-closed. `GoalCommandDecision` refuses contradictory field sets. **A stale version on a corrupt goal gives no alert** (SR-91). |
| `COMMAND_CHECK_ORDER` | The 14 steps match §4.2. It is built from `ERROR_CHECK_ORDER` in code, and the diff leaves `ERROR_CHECK_ORDER` untouched. A test asserts the derivation (M2). Every refusal reason's error code belongs to its step. |
| Fingerprint (SR-72) | Both §1.3 vectors match. Upper case, mixed case and a `UUID` object give the same value. `ValueError` for 17 odd ids: braces, `urn:uuid:`, no hyphens, leading or trailing space, trailing newline, a fullwidth digit, an Arabic-Indic digit, too short, too long, empty, `not-a-uuid`, int, `None`, bytes, a list, and underscores. `ValueError` also for 7 bad `path` values: none, empty, a wrong key, an extra key, upper-case keys, a list and a string. A `path` on a route without parameters, and a repeated parameter, also raise `ValueError`. |
| S01 fingerprint byte-identical | 1506 comparisons between this tree and the `HEAD` package, exported with `git archive` and imported side by side: 502 bodies (both golden goal examples and 500 random bodies) × 3 routes without parameters. All equal. The S01 golden-vector test is unchanged. |
| Consumer tolerance (D-29, SR-71, M3) | T1 to T8 match the table in §8. Unknown `tenant_id`, `status` and `capabilities` in the payload are dropped, and the envelope's tenant is used. A float, a large integer or a nested float inside an unknown field is rejected. Unknown envelope fields, a mismatched `payload.goal_id`, `aggregate_version` 1, a wrong `from_status` and a non-object payload are rejected. `on_dropped_fields` is keyword-only and has no default (calling without it gives `TypeError`). It is called once, with the event type and the count only. The input is not mutated, and rejections do not echo the dropped value. A `true` inside an unknown field is accepted and dropped. That is correct: the number rule is about numbers. |
| Cursor (D-19, D-31) | The content is `{"g": <goal>, "p": <position>, "v": 1}` as RFC 8785 JSON, 75 characters long at most for the largest position, and holds nothing shared between tenants. I tried 25 forged or bad cursors: another goal, `v` 2 or missing, an extra key, spaces, an upper-case goal, `p` set to -1, the maximum plus one, `true`, `5.0` or `"5"`, a list, `null`, a string, a number, non-UTF-8 bytes, a duplicate key, padding, 129 characters, empty, `+`, one character changed, and a non-string. Each raises only `InvalidEventCursorError`, and the value is never repeated. The 422 for a foreign cursor is identical to the one for garbage. 11 bad queries (`limit` set to 0, 101, `05`, `+5`, `1.0`, empty, repeated, or an Arabic-Indic digit; an unknown parameter; a repeated cursor; a 129-character cursor) all give 422, and none echoes a name or value. |
| Audit model | Valid baselines pass (the examples, *no change*, a transition refusal, a version conflict, an early refusal), and so does the invalid example being refused. 42 of 43 contradictory records are refused, among them: applied without an event, an illegal pair, version +2, a refusal reason on an applied record, a *no change* record that moved, a refusal with `to_status` or an event, a wrong code, a transition judged on a stale version, request fields before validation, `command` on `body_invalid`, 6a for pause, an alert at step 4, `invalid_previous_state` without an alert, agent mixed with a human role, `actor_type` not fitting the roles, unsorted, repeated or unknown roles, `system`, extra fields (`note`, `intent`), bad id or time formats, and a bool or float version. The one accepted is SR-92. No field can hold request text: every field is an enum, a UUID, a bounded integer, `OpaqueId` or a time. `request_id` is server-made (`"req-" + uuid4().hex`, `app.py`). The largest record is 953 bytes, under the 2048 limit. |
| 422 details | Command bodies with unknown `tenant_id`, `status` and an invented name give `loc: ["body", "*"]`. Wrong values (strings, a nested object, a list) appear in no `loc` or `msg`. The S01 `GoalCreateV1` rule is unchanged: an invented name and a value are not echoed. |
| Widened S01 assertions | `test_error_codes_exact_d03_set_plus_q8_and_adr_q7` still pins the 13 S01 codes exactly and now also 15 in total. `test_every_client_error_code_has_a_check_step` still requires the S01 order to cover exactly the S01 codes, and adds that the two new codes are on the command route only. CT-017 and CT-028b keep their 13-code and `server_side` assertions and add the new codes on top. `test_request_fingerprint_binds_method_route_and_body` passes a path and adds the `ValueError` case. The outbox column test keeps the S01 set exactly and adds the seven 0003 columns by name. None of these assertions was weakened. |
| Private data | None added. The only email-like values in scope are the existing synthetic test values on `example.com` and `example.invalid`. |

### 9.3 The implementer's three choices

| Choice | Decision |
|---|---|
| A *no change* pause of a paused goal whose stored status is corrupt raises the alert | **Agreed.** Corrupt data is reported whenever a decision sees it. The audit model allows the alert on *no change*. The same rule should cover a stale version (SR-91). |
| A 422 `loc` echoes only the field names of that request | **Agreed.** It is stricter than the S01 rule and needed for NEG-02, where `tenant_id` and `status` are real names in other contracts. The S01 request keeps its rule, so no S01 answer changes. |
| `tenant_not_active` and `idempotency_key_conflict` records may carry request fields when they are found inside the transaction | **Agreed.** At that point step 8 has passed, which is what §6.2 asks for. The model must then also require what step 8 proves (SR-92). |

### 9.4 Findings

| ID | Severity | Finding | Required action |
|---|---|---|---|
| **SR-91** | Low | `decide_goal_command` checks the version first and returns `version_conflict` before it computes the alert. A stale request on a goal with a corrupt stored status raises no alert, although the docstring says "gives `alert` for every command". The audit model also forbids an alert before the transition step. | **One of the two, before commit:** (a, recommended) compute the alert before the version check, keep it on the `version_conflict` decision, and allow `alert` at step `row_version` in `AuditRecordV1`, with one test each; or (b) change the docstring to "for every command with the current version". |
| **SR-92** | Low | `AuditRecordV1` accepts a `tenant_not_active` or `idempotency_key_conflict` record that carries `expected_row_version` and `reason_code` but has `goal_id` `null`. Request fields mean step 8 passed, and step 8 proves the path id was a UUID, so the record contradicts itself. | **Required before commit:** if `reason_code` is set, require `command` and `goal_id` (for every reason), and add the case to the negative tests. |

### 9.5 Commands

| Command | Result |
|---|---|
| `.venv/bin/python -m pytest packages/contracts/tests tests/contract -q -p no:cacheprovider` | 2040 passed in 4.52s |
| Probes `t1/p1_decide.py`, `p2_fp.py`, `p3_more.py`, `p4_audit.py` (scratchpad, root `.venv`, contracts 0.4.0 from this tree) | 0, 0, 0 and 1 mismatches; the 1 is SR-92 |
| `check_question_ids.py` | exit 0, 171 registered, 0 findings |

## 10. Re-check of S02-T3 (SR-88, SR-89, SR-90, CODEOWNERS), 2026-12-25

**Reviewed versions** (sha256, first 12 hex digits):

| File | sha256 |
|---|---|
| `FROZEN.toml` | `17556da5c0fb` |
| `docs/process/README.md` | `174f88eab826` |
| `check_frozen_records.py` | `0f9466ca8272` |
| `check_question_ids.py` | `dc2db1d0e47d` |
| `test_records_guard.py` | `807599e8d9cd` |
| `.github/CODEOWNERS` | `75630f407b81` |
| `ci.yml` | `a86188116d29` |

### 10.1 Verdict for T3, separate from T1

**Approved to commit as it stands.** SR-88, SR-89 and SR-90 are fixed. SR-87 stays with the owner, before pull request 1 is merged. SR-93 is an owner action that should follow right after the T3 commit is pushed.

### 10.2 Tampering cases, run again (my script `tamper9.sh`, throwaway git copies)

| Case | Exit | Judgement |
|---|---|---|
| Control, base with the manifest; control, base without it | 0, 0 | |
| `chmod +x` in the working tree; mode 100755 in the index only | 1, 1 | SR-89 fixed |
| `docs/evidence` replaced by a symlink to an identical copy; record replaced by a symlink | 1, 1 | SR-89 fixed |
| Hidden file in a closed directory | 1 | |
| **Entry removed and record edited, base without a manifest** | 1 | SR-88 fixed: compared with the commit that added the manifest |
| **Manifest deleted in one commit, re-added without the entry, record edited** | 1 | every adding commit is a base |
| **Adding commit rewritten while the original is still on a branch** | 2 | refused as rewritten history |
| Adding commit rewritten, original branch deleted and pruned; fresh clone after the force-push | 0, 0 | **the stated gap** (SR-93) |
| Same as above, with the original commit tagged under `audit/` | 2 | the tag closes the gap |
| Unregistered next ID written with U+2011 or U+2212 | 1, 1 | SR-90 fixed |
| Register skips ahead with a matching "next free" note | 1 | SR-90 fixed |
| Aliases (`Q-71 (Q-9)`, `Q-11a`, `ADR-Q7`, a "next free" mention) | 0 | no false alarm |

### 10.3 Points to judge

| Point | Decision |
|---|---|
| **The remaining gap** (amend or rebase, force-push, a fresh clone keeps no trace) | **SR-93, Low.** It is real until the first merge to `main`. A session that can push to the work branch can move the anchor. Owner action, preferred: once the T3 commit is pushed, push the annotated tag `audit/frozen-manifest-<short sha>` at it. `protect-audit-tags` already makes it immutable, CI fetches tags with `fetch-depth: 0`, and the check then refuses a rewritten history in any clone (tested above). Blocking force-pushes on the work branch also works. Accepting the gap until the merge is the weaker option. |
| **"An entry added wrongly can never be removed"** | **Right as the default,** and correct for D-40, which never narrows. But README's route ("an owner ruling and a reviewed change to the check") means changing the guard itself, which is the very bypass the check exists to block. **Recommended, not blocking:** a data-only, owner-only route in place of a code change. A `[[released]]` table, append-only in the base comparison, where each row names the path and a dated section of a ratified decision record. The check accepts a removed entry only if such a row exists and the named heading is in the record at its anchored prefix. Until it exists, README should say that a wrong entry stays and that the record is superseded by a new file. I checked §8.2 again: no entry is wrong today. |
| CODEOWNERS | The added lines cover `docs/process/`, both checkers, the guard tests, `AGENTS.md`, `docs/specs/`, `.github/workflows/` and `.github/scripts/`. That matches R3 and goes further. It takes effect only with code-owner review turned on in `protect-main`. |
| Residual, accepted | Before the merge, another pushed branch that adds its own manifest (for example a cherry-pick of the T3 commit) makes this branch's check exit 2 until that branch is deleted. It fails closed, so it is accepted. |

### 10.4 Commands (real tree; both checks re-run after appending §9 and §10, the test run and the scan before, with §8 in place)

| Command | Result |
|---|---|
| `check_frozen_records.py --require-base` | exit 0, 56 records, 0 findings; NOTICE: the manifest was never committed, so the comparison is skipped |
| `check_question_ids.py` | exit 0, 171 registered, 0 findings |
| `tests/.venv/bin/pytest tests/ci -q -p no:cacheprovider` | 491 passed in 48.55s, exit 0 |
| `tests/.venv/bin/pytest tests/ci/test_records_guard.py -q -p no:cacheprovider` | 53 passed in 21.52s |
| `make scan-secrets` | PASS, exit 0 (working tree clean; history: no finding outside the 12 baselined fingerprints) |

## 11. Re-check of S02-T1 after SR-91 and SR-92, 2026-12-25

**Verdict: T1 approved to commit.**

**Files.** A hash comparison of all 61 files in scope against §9 found exactly the five files that were named as changed, and nothing else:

| File | sha256 (first 12 hex digits) |
|---|---|
| `commands.py` | `7ec4846100a9` |
| `audit.py` | `7eaf1ef14d30` |
| `test_audit_and_event_page.py` | `473494aeec63` |
| `test_goal_commands.py` | `1dd31178a0bf` |
| `STATE_MACHINES.md` | `b6e3abc9bf02` |

**SR-91, option (a): fixed.** The alert is now computed before the version check. My re-run of `p1` asserts the alert on every stale request against a corrupt goal: 0 mismatches. One side effect: for `paused_budget`, a missing `status_entered_at` now raises `ValueError` even when the version is stale. That fails closed, and the column cannot be null.

**SR-92: fixed.** A record that has `reason_code` set must also have `goal_id`; re-run of `p4`: 0 mismatches.

**The reversed negative case is accepted.** The audit rule is now "no alert before the goal was read". So a `version_conflict` record with an alert is legal, which is consistent with SR-91. It stays illegal for `goal_not_found`, `capability_missing` and `validation_failed`, and for `goal_not_found` when `from_status` is set. All of these were checked.

**Tests.** `pytest packages/contracts/tests tests/contract`: 2095 passed.

**Committing T1 before T2.** I see no security reason against it. CI runs only on pull requests and on pushes to `main`, and no evidence or gate may cite this intermediate commit as green. HEAD plus only the T1 files, in a throwaway copy:

- `uv lock --check --offline`: exit 0.
- `packages/persistence/tests/test_schema_contract.py`: 7 passed.
- The database tests were not run.

**Recommended.** `apps/api` (`==0.3.2`) and `packages/persistence` (`==0.3.0`) keep stale pins at HEAD until T2 and T4 land. The uncommitted changes in those tickets move both to `==0.4.0`. Commit those two lines with T1 if their owners agree, because contract §9 makes them part of the bump. Next finding ID is still SR-94.

## 12. Pre-commit review of ticket S02-T2: migration 0003, operator steps, migration scan, 2026-12-25

**Verdict: T2 approved to commit once SR-96 and SR-97 are fixed and the two design texts below are changed.** SR-94 and SR-95 are recommended, not blocking.

**Files reviewed.** I recorded the sha256 of all 27 files in scope before testing. Those that the findings below depend on (first 12 hex digits):

| File | sha256 |
|---|---|
| `0003_s02_events.py` | `b6f9972d9df7` |
| `migrations/env.py` | `2a4f96990139` |
| `role_catalog.py` | `720d48d3671e` |
| `infra/local/s02-operator.sh` | `576080f7c24d` |
| `infra/local/run-with-env.sh` | `c4aeed65aa44` |
| `infra/local/rotate_local_passwords.py` | `465725fe3949` |
| `tests/ci/check_migrations.py` | `9019d166428f` |
| `tests/ci/test_ci_checks.py` | `eee622df4ccf` |
| `test_check_migrations_reviewed.py` | `632392238433` |
| `test_migrations_db.py` | `fbcf66dd8141` |
| `S02_DB_RELAY_DESIGN.md` | `f2205f7e6d9b` |

The full list is kept in the reviewer's scratch notes. `infra/local/.env` was not read.

### 12.1 What I ran

I used my own throwaway compose project `s02rev-a4742f67`: the pinned postgres 17.12 image, a random loopback port, random passwords, and the product init scripts. On it I ran the product `s02-operator.sh` unchanged (`REVENUEOS_ENV=test`) and `revenueos-migrate`. All data was synthetic.

**Migration and operator steps.**

| Check | Result |
|---|---|
| Migrate before step A | refused: `target_role_missing` (relay) |
| Roles after step A | not superuser, no BYPASSRLS, no INHERIT, no membership; CONNECT on both product databases only; SCRAM verifiers stored |
| Step A when the purge role holds DELETE at 0002 (SR-77) | refused, "nothing was given there" |
| Step A when the purge role has a membership | membership removed |
| Step B at 0002, and again after a downgrade | refused, "nothing was given" |
| Step B at head | DELETE granted |
| An S01 row that is already published | 0003 stops on `outbox_events_published_needs_receipt`; nothing changes, still at 0002 |
| S01-shaped data (8 events of 3 tenants) | upgrade backfills the 8 ledger rows |
| Policies at head | exactly the 6 role-bound policies, with the text the design gives, and 7 tenant policies; FORCE RLS on the 3 new tables |
| Relay grants | 15 SELECT and 9 UPDATE columns, no table grant |
| App grants | 14 INSERT columns on the outbox, 5 UPDATE columns on goals |

**Downgrade guards.** Each one refused alone, and nothing changed:

- `m0003_down_inbox_empty`
- `m0003_down_no_quarantine`
- `m0003_down_audit_empty`
- `m0003_down_no_goal_moved`
- the `response_status` CHECK, for a stored command key

A clean downgrade left 0 role policies, 0 relay columns, the purge role without DELETE, and no `m0003` constraint. The upgrade after it left the purge role without DELETE until step B.

**`check-events`.**

- 0 findings on a clean database; a quarantined event and an event waiting 2 h give exit 3.
- It refuses a limit below 2880.
- It prints ids and ages only.

**Probes, `p_main.py`: 97 of 97 as expected.**

- **Relay reads.** Every non-relay column, `*`, a WHERE on payload and RETURNING payload all give 42501. Every other table gives 42501, and so does `row_security = off`.
- **Relay writes.** Changing an identity column, INSERT, DELETE, TRUNCATE, CREATE, SET ROLE, and backdating `published_at` all give 42501.
- **Receipt.** The SR-84 cases: no receipt, an invented receipt, an unknown consumer, an uncommitted inbox row, and another tenant's inbox row. All refused, with context A and with context B.
- **Quarantine (SR-79).** Release, publish, attempts reset and reason change all touch 0 rows.
- **App and purge.** The app role cannot insert an outbox row without its ledger row, and cannot set `published_at` or `next_attempt_at`. The purge role deletes only the 2 expired keys, with or without a context, and gets 42501 on RETURNING, on any WHERE, and on every other table.
- **Before 0003 and after a downgrade.** The purge role gets 42501 on DELETE, with and without a context.

**Other checks.**

- 0001 and 0002 are byte-identical to HEAD (`ec9997e534f8551d…`, `eb8f7f8a24c7f81b…`).
- My probe migration gives exactly **8 findings**. An evasion file with split strings, an f-string grant, default privileges, a role grant, NO FORCE, BYPASSRLS, CASCADE and a dropped receipt column gives 11 findings.
- The scan of the product tree: 5 files, 0 findings.
- `pytest packages/persistence/tests` against my container: 205 passed.
- `pytest tests/ci`: one run gave 12 failures, all in `test_gate_report.py`. Two later runs gave 491 passed. The Makefile and test files were being edited in the working tree at that time; I did not find the cause.
- `make scan-secrets`: PASS.
- My container was kept for the fixture-goal probe (§13) and the API suite (1009 passed on a tree still being changed; not counted as T4 evidence), then removed with its volume.

### 12.2 The six points

1. **`bounded_wait` on `claimed_until`: agreed. It cannot block acknowledging, expiring or reclaiming a lease.**
   - With a committed claim at the maximum lease (300 s) and the maximum backoff, all of these succeed: acknowledge (receipt and lease cleared), expire, reclaim with a new token at 300 s, an attempts-only update, and quarantine of the claimed row.
   - `claimed_until` or `next_attempt_at` set to now + 301 s, or to infinity, gives 42501.
   - A transaction that began before another relay's claim committed is refused (42501) if it then touches that row. A fresh transaction can expire the lease again. Only the token holder updates a leased row, so this is loud and never loses an event.
   - See SR-94 for the batch limit this sets.
2. **Pinned role names: env.py is right, the design is wrong.** Replace the sentence of design §1.5 that begins "`env.py` must run `assert_privilege_target_safe`" with:

   > "`env.py` runs `assert_privilege_target_safe` for the relay and purge roles as it does for the app role. Their names are fixed (`revenueos_relay`, `revenueos_purge`) because 0003 writes them into policy text. `REVENUEOS_RELAY_DB_ROLE` and `REVENUEOS_PURGE_DB_ROLE` may only repeat those names; env.py refuses any other value."

   Also change the last sentence of the `bounded_wait` bullet in §1.4 to: "The `claimed_until` part was added by the implementer and checked by the reviewer (S02_SECURITY_REVIEW §12)."
3. **The positive control: it must use QA's fixture as committed.**
   - QA has now renamed the policy in the fixture itself (`tests/security/fixtures/good_migrations/0001_clean.py`, uncommitted), so the in-test `.replace(...)` changes nothing.
   - A test that rewrites its own input can pass on text that no committed file holds. See SR-97.
4. **Changed S01 persistence assertions: all widened, none weakened.**
   - The table set becomes S01 plus the 3 new tables.
   - The policy count is 1 + the role-bound policies, compared by name.
   - Columns are compared for all 3 new tables.
   - The status CHECK is now chosen by its name.
   - The 0002 round trip now also asserts the exact S01 grants at 0002, and `catalog_differences == []` at head.
   - `response_status`: 201 and 409 are refused, and 200 and 202 are accepted.
   - New: a 0001/0002 byte pin, the refusal of other relay or purge role names, and settings refusals.
   - Nothing was removed without a stronger replacement.
5. **The two new passwords: never printed, never in process arguments, never in logs.**
   - Over steps A, B and check-events I took 29,259 process-list samples, 501 of them showing the operator or psql. 0 of them contained either password.
   - The operator output and the container log also contained neither (0 matches).
   - `docker compose exec -e NAME` passes the variable name only.
   - The rotation script sends SCRAM verifiers.
   - Residual: see SR-95.
6. **Can a later change to both the migration and the scan list pass unnoticed? Yes, today. See SR-96.**

### 12.3 Findings

- **SR-94 (low, design).** `batch` 1…100 contradicts lease ≤ 300 s.
  - The lease must be at least batch × consumers × `dispatch_timeout` + 10 s, so at `dispatch_timeout` 10 s with one consumer, `batch` can be at most 29.
  - Add to the `batch` row: "at most (300 − 10) ÷ (consumers × `dispatch_timeout`)".
  - The relay's startup check must refuse anything larger.
- **SR-95 (low, recommended).** Step A sends the plaintext password in `ALTER ROLE … PASSWORD :'relay_pw'`.
  - It is never printed. But with the default `log_min_error_statement`, a failing statement would be written to the server log with the password in it. I could not make that statement fail, so this is reasoned, not shown.
  - The S01 inspector fixture uses the same pattern.
  - Recommended: send a SCRAM verifier, as `rotate_local_passwords.py` does.
- **SR-96 (medium, required).** 0003 is the one file allowed to contain the 6 role-bound policies and to drop the receipt constraints, and it is not byte-pinned.
  - A later edit to 0003 together with `ROLE_POLICIES` in `check_migrations.py` and `role_catalog.py` passes CI. Only review would stop it.
  - The scan also grants that permission by file name alone: a file named `0003_s02_events.py` in another migrations directory got 0 findings.
  - Required in the T2 commit:
    - pin the sha256 of 0003 in `test_schema_contract.py` next to 0001 and 0002, and in `check_migrations.py` as is done for 0001;
    - grant the 0003 permission by path, not by file name.
  - Owner action: add these three paths to CODEOWNERS:
    - `/packages/persistence/src/revenueos_persistence/migrations/`
    - `/packages/persistence/src/revenueos_persistence/role_catalog.py`
    - `/tests/ci/check_migrations.py`
- **SR-97 (low, required).** `test_sec21_positive_control_has_no_false_positive` rewrites the fixture before scanning it, and never asserts that the rewrite happened.
  - Required: remove the copy-and-replace and scan `tests/security/fixtures/good_migrations/` unchanged.
  - QA's fixture rename is committed with T2.

Next finding ID: SR-98.

## 13. Decision on the fixture-goal mechanism (S02 list §3.2, §8 item 3), 2026-12-25

**Verdict: approved, with one required change made in the same change that removes the `report_blocked` line.**

**What I reviewed.** I read the module itself, and its users in `test_s02_transitions.py` and `test_s02_authz.py`. Their sha256 (first 12 hex digits) are below.

| File | sha256 |
|---|---|
| `tests/security/_fixture_goals.py` | `931f95e75ed7` |
| `tests/security/test_s02_transitions.py` | `22be9c9812ce` |
| `tests/security/test_s02_authz.py` | `79108ff6c17a` |

### 13.1 The checks

- **Product code cannot reach it, and the API is not involved.** The module lives under `tests/security/`. No file under `apps/` or `packages/` imports from `tests` (searched). The module connects only through `connect_app`, which refuses any user but the app role and runs the A-13 identity check. It uses no migration URL, no superuser, no DDL and no clock change.
- **It cannot write into another tenant.** The tenant context is set with `set_config(…, true)` inside the transaction. Every row is checked by the D-05 `WITH CHECK`.
  - On my container, the app role inserting a goal of tenant B in context A gets 42501.
  - All 7 corrupt goal rows I tried are refused by the 0003 CHECKs (23514), and the 2 valid fixture shapes are accepted.
  - The mechanism therefore cannot make a row that the schema forbids.
- **It cannot be taken as proof that the API reaches a state.** The module text and every user say "fixture goal" in their docstrings. That includes S02-SEC-22 in `test_s02_authz.py`: a use the list did not name, but a correct one, because it shows the refusal of a stored resume. No test asserts event continuity on a fixture goal, which is right: the goal is at version 3 with only the version-1 event.
- **It does not make a row of my list pass for the wrong reason.** Every refusal is asserted with the goal unchanged and its audit reason. Every success is asserted with the new version and status.

### 13.2 Required change (QA)

`fixture_goal` must refuse to run unless the connection's `current_database()` is `revenueos_test`. Today a DSN for the development database would put rows in states that no product path writes into that database.

### 13.3 Corrupt stored statuses (NEG-19, NEG-22) and the moved host clock in S02-SEC-32

No permanent test may drop constraints. Instead the guarantee is split into three parts, each with its own owner:

1. **Schema (owner: the T2 implementer).** Add to `test_migrations_db.py` a test that, as the app role, inserts each corrupt shape and expects 23514 with the constraint named. The shapes are those of my probe: paused or `paused_budget` without an interrupted status; `paused` from `paused`, from `cancelled` or from an unknown value; an interrupted status on a goal that is not paused; and `paused_budget` without `status_entered_at`.
2. **Decision (already covered).** The contract tests of `decide_goal_command` cover corrupt input (§9, §11).
3. **Wiring (owner: the T4 implementer).** Add to `apps/api/tests` a unit test with a stub goal row in a corrupt status and with the host clock patched far ahead. It must show three things:
   - the contract answer;
   - `goal_command_alert` in the log and `alert` in the audit record;
   - an outcome that does not change with the host clock.

The implementer's scratch run with the constraints dropped stays evidence only. QA keeps S02-SEC-32 as written, and the corrupt and moved-clock parts are cited to the tests in items 1 and 3.

## 14. Finding registered before the T4 review, 2026-12-25

- **SR-98 (medium, required before T4 is committed).** The API starts and reports ready when its app URL names the relay role or the purge role. QA reported this. I have not reproduced it yet; it will be reproduced in the T4 review.
  - Both roles lack the API's grants, so the goal routes would fail rather than leak. But readiness would be a false report.
  - A process holding the relay URL also holds an identity that sees waiting outbox rows of all tenants. D-27 keeps those strings out of the API for exactly that reason.
  - The fix being made is an allowlist of the user name, checked before connecting and again after it (`current_user`). It must refuse in every profile.
  - Judged in the T4 review, together with D-47 and point 7 of that request.

Next finding ID: SR-99.

## 15. Two QA decisions: the scope of §13.3, and the S02 scratch cluster, 2026-12-25

### 15.1 Scope of §13.3

§13.3 covers only goals in corrupt statuses written into the shared `revenueos_test`. It does not cover a separate, empty throwaway cluster. There, dropping constraints is allowed by list §3.2 rule 5, and rows 01 and 06 (MUT) require it.

**Decision: QA restores all five cases as permanent tests on the scratch cluster of §15.2:**

- S02-SEC-06, twice;
- the receipt-constraint mutation of S02-SEC-01, twice;
- the N-49 step of S02-SEC-51 (`published_without_inbox_row`).

Each case must show two things: its row passes with the constraint in place, and the same row fails once it is dropped. That is the reviewer's MUT check, run on every run instead of once. I re-check it when QA reports them.

### 15.2 `tests/fixtures/s02_scratch.sh` and the `fi_stack.sh` changes

**Verdict: approved, with one required change.**

**Files reviewed** (sha256, first 12 hex digits):

| File | sha256 |
|---|---|
| `s02_scratch.sh` | `9c22e9afb9fe` |
| `fi_stack.sh` | `a063dd3b1a24` |
| `test_s02_scratch_cluster.py` | `654e014f84b3` |

**What I ran.** I ran the script myself as project `revenueos-fi-rev-s02`.

- **Refusals.** These are refused before any Docker call:
  - the project names `revenueos-local`, `revenueos-gate`, `revenueos`, `revenueos-fi_x` and an empty name;
  - a database name that is not `s02_…`;
  - `CI=1` without the other conditions;
  - `REVENUEOS_ENV=production`.
- **A full run.** `up`, `new`, step A, migrate, step B and `down`: all gave exit 0. The 6 role-bound policies were present.
- **State files.** The state directory had mode 700 and the env file mode 600.
- **Cleanup.** `down` reported 0 containers and 0 volumes, and removed `build/fi/revenueos-fi-rev-s02`.
- **Other stacks.** No other project's container or volume was touched.

**Code reading.**

- **Project name.** The project name always ends in `-s02`. Every `compose` call passes `-p`. The operator gets `COMPOSE_PROJECT_NAME` and the scratch env file. I checked that this environment variable overrides the base file's `name: revenueos-local`.
- **Volume removal.** `down` never uses `-v`. It removes only the one volume, and only when its project label matches.
- **Cleanup on failure.** The test module runs `down` both before `up` and in `finally`. `fi_stack.sh down` now also removes a scratch cluster that was left behind.
- **Passwords.** They are generated and checked before the file is written. `fi_stack.sh` also checks that the 6 are distinct.

**Process list.** I took 58,588 samples during the run. The two new passwords never appeared in them, in any output, or in the container log. A connection string is printed only by `dsn`, and test code captures it; a failing test shows only stderr.

**Required change.** `up` takes a free port from the operating system. The Linux ephemeral range here is 32768–60999, which includes 55432. So, while the local stack is stopped, the scratch cluster can take the developer port. It must refuse the same reserved ports as `fi_stack.sh`:

- 55432, 55433, 8000, 8001 and 58000;
- the two port keys of `infra/local/.env`, read in the same way, and only those keys.

### 15.3 Finding outside both tickets

- **SR-99 (low, separate ticket).** The S00 init script `infra/local/db/init/10-roles-and-databases.sh` (line 34) passes the owner and app passwords as `psql -v owner_pw=… -v app_pw=…` arguments. During the first boot of every stack, local included, they show in the host's process list: I saw them in 3 samples.
  - The two S02 passwords are not affected; §12 point 5 still holds.
  - Recommended: read them with `\getenv`, as `s02-operator.sh` does.

### 15.4 For the record

The 12 failures of `test_gate_report.py` (§12.1) came from QA adding test files during the run: that test lists the files at import and again later. The three SR-96 paths are now in `.github/CODEOWNERS` (checked).

Next finding ID: SR-100.

## 16. Final re-check of S02-T2 (SR-94 to SR-97, SR-99), 2026-12-25

**Verdict: T2 approved to commit**, with two conditions:

- Section 10 of `S02_DB_RELAY_DESIGN.md` is left out of the commit.
- The section 3 changes made for T5 are left out too.

Both are still being edited and both belong to T5. They are reviewed with T5. The design sections 1 and 2 changes reviewed in §12 are committed.

**Hashes.**

- The 9 changed files have exactly the sha256 prefixes the coordinator named.
- `0003_s02_events.py` is still `b6f9972d9df7`.
- Every other file of the §12 table and of my full list is unchanged.

**What I ran.** I used two new throwaway containers and then removed them, with their volumes.

**SR-96: fixed.**

- 0003 is pinned by sha256 in `check_migrations.py` and in `test_schema_contract.py`, and is trusted by its resolved full path.
- In a copy of the repository, changing `300 seconds` to `301 seconds` in 0003 gave `0003 IS NOT THE REVIEWED FILE` and a policy finding.
- The same bytes in another directory gave 20 findings.
- My earlier evasion file named 0003 now gives 5 findings.
- My probe migration still gives 8.
- The product tree gives 0.
- CODEOWNERS now holds the three paths.

**SR-95: fixed.**

- Step A sends SCRAM verifiers computed by `rotate_local_passwords.scram_verifier`. The password reaches Python by variable name only.
- Both roles store `SCRAM-SHA-256$…`, and both logins work.
- After step A with a new password, the old one is refused.
- In 91,394 process-list samples and in the container log, neither password appeared.

**SR-97: fixed.** The positive control scans the committed fixture unchanged.

**SR-94.** The design table now gives the limit (at most 29 with one consumer and 10 s). The startup check moves to T5 and is not part of this commit.

**SR-99: fixed.** I sampled process arguments during a first boot of each version:

| Init script | Init psql seen | Owner password matches | App password matches |
|---|---|---|---|
| HEAD (positive control) | 549 | 6 | 6 |
| new | 673 | 0 | 0 |

Both versions stored SCRAM verifiers.

**`test_corrupt_goal_row_is_refused`.** It covers 13 shapes. Each is tried by INSERT and by UPDATE, gives 23514 with the constraint named, and is followed by a valid control row. Result: 13 passed.

**Other tests.**

- The persistence suite: 219 passed.
- `tests/ci`: 492 passed. The only failure is `test_s01_reviewer_probe_p9_all_14_sec79_tests_removed_counts_fixed_fails`, the P9 failure the coordinator named; it is not counted against T2.
- `make scan-secrets`: PASS.

**Makefile.**

- `migrate`, `test` and `check-events` run steps A and B inside the SR-12 operator windows.
- A failing step stops the target.
- The API database tests get the owner URL on the gate stack only. That is the same precedent as the persistence suite, and the API itself never connects with that URL.
- No objection.

## 17. Pre-commit review of S02-T4 (commands and event read) and SR-98, 2026-12-25

**Verdicts.**

- **T4: approved to commit.** SR-98 is fixed.
- **Makefile: approved** (§16).
- **T2 and T4 can be committed as one change**, under the §16 conditions. SR-100 and SR-101 below do not block that commit.

**Hashes reviewed** (sha256, first 12 hex digits). The full list is in the reviewer's scratch notes. The 8 SR-98 files have the prefixes the coordinator named, for example:

| File | sha256 |
|---|---|
| `profile_safety.py` | `4eb50f4a5420` |
| `app.py` | `3aca229a9cec` |
| `store.py` | `4db405dc73fb` |
| `capabilities.py` | `3f1d2987afb3` |
| `tokens.py` | `aaa0e2a9d655` |
| `http_checks.py` | `1178b4f4c051` |
| `config.py` | `6eee65d45193` |
| `API_DESIGN.md` | `95cb0368008a` |
| `S02_COMMAND_CONTRACT.md` | `75f950c5df96` |

### 17.1 What I ran

I used a fresh throwaway container: product steps A and B, then 0003. All data was synthetic. The container was removed afterwards.

- **The apps/api suite:** 1134 passed, 0 skipped, with the database tests included.
- **My own probes** (`probe_t4.py`): 59 passed. The three that "failed" are SR-98 cases where the API did start, but connected as `revenueos_app`, as explained below.

### 17.2 The nine points

1. **Error order and D-47.** Three mixed agent-and-human tokens, a bad signature, an unknown tenant and a non-token were sent to all four routes.
   - Every one got the same 401, with the same body and headers, and none was audited.
   - 413 and 415 still come before 401.
   - `agent` alone gets 403 and is audited.
2. **Tenant isolation.** On the command route and the event route, another tenant's goal and an unknown goal give the same 404, with the same body and headers.
   - Their audit records are equal except for ids and times, with `goal_not_found` and no `from_status`.
   - Their log lines carry the same field names.
   - The other tenant's rows are unchanged, and it gets no audit row.
3. **Replay.**
   - A goal key sent to a command, and a command key sent to `POST /v1/goals`: 409, never 500.
   - Another principal with the same key: 409.
   - The principal and fingerprint are compared before the stored answer is parsed (`_is_same_request`).
   - 12 concurrent requests with the same key gave one event and 12 identical 200s.
   - 12 concurrent cancels at the same version gave 1 applied and 11 `version_conflict`, with 12 audit rows.
4. **Transactions.**
   - The fault points `after_goal_update`, `after_event_insert` and `after_audit_insert` each gave 503, and the goal, ledger, outbox, key and audit rows were all unchanged.
   - With `refusal_audit_write`, two refusals gave 503 and no audit row (D-36).
   - Nothing writes to `audit_log` with `RETURNING`.
5. **Cursor.**
   - It contains neither the tenant id nor the goal id.
   - Sent for another goal, it gets the same 422 as junk, and neither answer echoes the value.
   - With another tenant's goal and with an unknown goal, it gets the same answer.
   - Paging one event at a time while commands were written gave each version exactly once, in order.
6. **The four new fault values** are refused (`fault_inject` or `unknown_profile`) in `local`, `staging`, `pilot`, `production` and with an empty profile (20 cases).
7. **The relay and purge URLs, empty or set,** are refused in all four profiles I tried (16 cases). The control boots.
8. **Logs and audit rows** never contained any of these: the token or its signature, the raw key, a client-chosen command name, a client-chosen reason, field name or cursor.
9. **Changed S01 assertions in the four files: widened, none weakened.**
   - The ledger insert was added to the expected order.
   - All fault points are now listed.
   - The 500 check now also covers the two S02 routes.
   - The example user became `revenueos_app` because of the allowlist, and `example_app` is still refused in `test_keys_and_guard.py`.
   - The stored record now carries its status.

### 17.3 SR-98

**I could not get around it.** All of these are refused with `db_role`:

- the relay user, plain or percent-encoded;
- upper case;
- a NUL or a trailing space after the name;
- `?user=`, `&user=` and `?%75ser=` naming the relay;
- a URL with no user, with a `service` naming the relay or with a `passfile`;
- a login default `SET role` together with a membership, also per database (`set_role_in_effect`);
- a membership alone (`role_membership`).

**Three cases start, but as `revenueos_app`:**

- the URL carries `options=-c role=…` or `options=-c session_authorization=…`. The engine's own `options` replace those, and psycopg alone refuses both as FATAL;
- the URL names the app and a `service` names the relay. The user in the URL wins over the service file.

In all three, the connected check `current_user = revenueos_app` passed.

### 17.4 The implementer's questions

1. **Pin the app role name in env.py?** Yes, but later. This is **SR-100 (low)**.
   - Today a renamed app role fails closed: the API refuses to start.
   - But a migration can still grant the app's rights to any safe role named in `REVENUEOS_APP_DB_ROLE`.
   - Pin it as relay and purge are pinned, before the S02 gate.
2. **The S01 role cases now stop at the name check.** This is **SR-101 (medium, QA, before the S02 gate)**.
   - The cases are inspector, table owner and `probe_member` in `test_profile_safety.py`, and the `probe_app_free` control of `test_srq3_indirect_superuser.py`.
   - QA must call `revenueos_api.profile_safety.assert_db_role_check(engine, env)` and `revenueos_persistence.assert_db_role_safe` directly, with an engine of each of those roles, and assert the exact problem names.
   - The Q-100 control must assert that `probe_app_free` passes the connected check, and add the real `revenueos_app` made a transitive member of a superuser role on the throwaway cluster, expecting `member_of_superuser_or_bypassrls_role`.
3. **`/health/ready` runs only `SELECT 1`. Rating: low.**
   - Missing grants, an older schema and a read-only database all already fail each request closed, with 503 or 500.
   - Recommendation: no change in S02, and an owner question with "keep S01" as the default. Its text was given to the coordinator for registration.

**The two design points** (the read order of the goal and the key, and the host clock of `goal.created`) are settled. The contract now states the read order, and §374 already states the clock difference. No owner question is needed.

Next finding ID: SR-102.

## 18. Pre-commit review of S02-T5 (relay, dispatcher, purge), 2026-12-25

**Verdict: approved to commit**, together with design §3.3, K9 and §10, and the wiring (root `pyproject.toml`, `uv.lock`, `Makefile`, `tests/ci/check_no_outbound.py`). SR-102 and SR-103 do not block the commit.

### 18.1 What was reviewed and run

- **Files.** These are the reviewed bytes (sha256, first 12). The tree was unchanged when the review ended.
  - Makefile `c569797acec3`; `apps/workers/pyproject.toml` `bfeabf573926`; root `pyproject.toml` `63af234d1034`; `uv.lock` `a72511453958`; `tests/ci/check_no_outbound.py` `eccd92c85944`; design `efb0e61d94fa`.
  - `cli.py` `acfde079aae4`; `config.py` `b06cd075a9e4`; `queue.py` `60ff5c07d09d`; `relay.py` `f98bb993af6c`; `dispatcher.py` `a132c2ad20d6`; `safety.py` `5a1205aa7edd`; `purge.py` `bd15b9be6d65`.
- **Implementer suite.** `pytest -c apps/workers/pyproject.toml apps/workers/tests` gave **101 passed** in 78 s, on its own throwaway stack.
- **Other checks.** `check_no_outbound.py` gave 35 files and 0 findings. `uv lock --check --offline` gave exit 0.
- **My own probes.** These ran on my own container `s02rev-30eb2279`: steps A and B, then migration to 0003. They used the real `revenueos-relay` and `revenueos-purge` commands and synthetic data only. The container and its volume were removed afterwards (0 left), and the files holding passwords were shredded.

### 18.2 The changed claim

**The defect was real.** I ran the product claim with the retry condition removed. Five events of one tenant were claimed, and the oldest killed the process each time. After 8 rounds, all 5 were quarantined with attempts 8, and 4 of them were good events. D-49 allows no release.

**The fix ends it.** I ran the same case with the product claim, alternating as `_drain` does. Only the poison event was quarantined, at attempts 8. The 4 good events were published at attempts 2, which matches K9.

**Order.**
- The `NOT EXISTS` earlier-version test applies to both kinds of claim, so the per-aggregate order holds.
- A later version stays unclaimed while an earlier one is unpublished. I checked this with a rejected v2: v3 was left at attempts 0.
- Order across different aggregates was never promised.

**Starvation.** None. Each turn claims one batch of first attempts and one retry, so neither kind can block the other.

**Fairness.** **SR-102 (low, before the pilot profile).**
- Retries carry no per-tenant cap. The oldest due retry is taken first across all tenants.
- So one tenant with many failing events delays the retries of the others, by up to one dispatch timeout per event ahead of them.
- This is limited by `max_attempts`, the backoff and the held-event limit, and first attempts keep their per-tenant cap.
- Fix: rank retries per tenant as first attempts are ranked, or record the trade-off in §3.3.

### 18.3 The nine points

1. **URLs and the relay's reads.**
   - The relay refused, with exit 3 `other_role_url`, when given the migration URL, an empty inspector or purge URL, or `REVENUEOS_X_DATABASE_URL`.
   - The purge refused when given a relay or app URL.
   - The relay and app URLs swapped, and an app URL on another database, gave `db_role`.
   - `revenueos_relay` holds no SELECT on `payload`, `event_type`, `actor_*`, `correlation_id` or `trace_id`.
   - `queue.py` and `relay.py` do not name these columns. The relay hands the dispatcher only the event and tenant ids.
2. **Leases and races.**
   - Two concurrent claimers took 1 and 19 of 20 events, with no overlap.
   - After the lease ended, a late acknowledgement and a late give-back each changed 0 rows. The retry claim then took the event at attempts 2, and the old token still changed 0 rows.
   - K1 to K7, K10 and K14 are covered by the 101 tests.
   - **K8, run by me.** With PostgreSQL killed (SIGKILL) while a lease and its inbox row were committed, the relay exited 7. After the restart both survived. After the lease ended, the event was published at attempts 2, with 1 inbox row.
3. **Give-back.**
   - It runs only for claims not yet handed to the dispatcher, on a stop or when the dispatcher cannot connect. Like the acknowledgement, it needs a live lease and its own token.
   - A connection failure during delivery is a `DeliveryFailed`, which is counted.
   - A kill is never given back: the poison case above used up its attempts.
   - During a long outage, run-forever claims and gives back repeatedly without bound. This is harmless, because nothing is delivered, and the held-event check shows the events. **SR-103 (low, same timing as SR-102):** pause claiming for a while after an outage, rather than claiming again on every poll.
4. **The checks.**
   - Another database gives `db_role`: the app URL check fails before `check_same_database` runs. That check stays as a second check.
   - A consumer list other than exactly `delivery_probe` is refused.
   - SR-94: batch 30 is refused by the batch check. Batch 29 is refused with the default lease, by the lease check.
5. **Bad events.** Each was quarantined as `rejected` at attempts 1, with no inbox row:
   - an event of tenant A naming tenant B's goal;
   - an invalid `goal_id`;
   - a goal that does not exist;
   - `event_version` 99.

   Tenant B's own event was delivered.
6. **Purge.**
   - One expired key was deleted. The two live keys stayed.
   - A second purge, started while the role's single connection was held, exited 7 and deleted nothing.
7. **Fault and test-lease variables.** `REVENUEOS_FAULT_INJECT`, `REVENUEOS_FAULT_EVENT_ID` and `REVENUEOS_RELAY_TEST_LEASE_MS` were refused with exit 3 in the profiles local, staging, production and empty, for both commands (24 cases).
8. **Logs.**
   - A marker was placed in the intent, a payload field name and value, and the actor. It appeared in no output, and neither did a password or a `postgresql://` string.
   - Every key seen was in `LOG_KEYS`.
9. **No outbound network and no model library.**
   - The scan now covers `apps/workers/src` and every app's lock and project files.
   - The dependencies are 4 pins, with no HTTP, message or model library.
   - `uv.lock` contains no model library.

### 18.4 Still open

- **K11.** Only the database part was run: a client was killed after the goal update and before the event insert, and the goal stayed `accepted` at row version 1. The API case (contract NEG-38) remains **UNVERIFIED**, for QA.
- **K8 in the product suite.** K8 has not been added to the product suite. QA should add it.

Next finding ID: SR-104.

## 19. Three QA decisions: SR-101 problem names, the owner connection, and s02_scratch.sh, 2026-12-25

1. **SR-101: the second membership rule.**
   - **Decision.** QA's plan is sufficient proof. The rule is a deliberate second line of defence, not dead code, so it needs no finding of its own.
   - **Why it never fires today.** In `assert_db_role_check`, the shared `assert_db_role_safe` runs first and refuses any membership. So the full function reports `member_of_superuser,role_membership` and never reaches `member_of_superuser_or_bypassrls_role`.
   - **The full function.** QA asserts that real output.
   - **The second rule.** QA switches off the shared rule by monkeypatching `revenueos_persistence.assert_db_role_safe`, which the function imports at call time. Then:
     - the real `revenueos_app`, made a transitive member of a superuser role on the throwaway cluster, must report exactly `member_of_superuser_or_bypassrls_role`;
     - plain `revenueos_app` with the same switch-off must pass. This is the control against false positives.
2. **SR-101: connecting as the table owner.**
   - **A-13 forbids only the superuser.** S01-ratified §5.1(4) says the local superuser is never used by the app or the tests. `revenueos_owner` is NOSUPERUSER NOBYPASSRLS (`10-roles-and-databases.sh`, line 40). It is the migration role that the tests already use.
   - **Decision.** The owner connection is allowed in QA's direct case, under these limits:
     - Only on the throwaway or fi cluster, never the local stack.
     - The connection string comes from the fixture's generated settings, never from a file. `check_dsn_hygiene` must stay at 0 findings.
     - The case only calls the two checks, expects the refusal `owns_schemas`, and rolls back. It writes nothing.
     - `s02_scratch.sh dsn` keeps refusing the owner.
3. **s02_scratch.sh** (`a8d683771c88`) **with fi_stack.sh** (`e2a881ddab78`): **approved, except SR-104.**
   - **Refusals I ran.** `pg-kill` was refused before any Docker call for the project names empty, unset, `revenueos-local`, `revenueos-gate`, `revenueos-fi;x`, `revenueos-fi/../x`, upper case, a leading space and a trailing `-`. Without its state file, it was refused as "no scratch cluster".
   - **Compose resolution.** `compose config` (nothing started) resolved project `revenueos-fi-zzrev-s02`, volume `revenueos-fi-zzrev-s02_pgdata` and no `container_name`. A hostile `COMPOSE_PROJECT_NAME=revenueos-local`, in the environment and in the env file, did not change that: `-p` wins.
   - **The local and gate stacks are out of reach.** The fixed volume `revenueos_local_pgdata` cannot be used, because the fi file requires `${REVENUEOS_FI_VOLUME:?}`. Unsetting the inherited port and volume variables is correct. The new `RUN_CMD` exports are plain binary paths.
   - **SR-104 (medium, fix before QA's S02 run; derived from the code, not run).**
     - **The collision.** `fi_stack.sh` accepts the project `revenueos-fi-s02` and keeps it in `build/fi/revenueos-fi-s02` with volume `revenueos-fi-s02_pgdata`. Those are exactly the names `s02_scratch.sh` derives for the parent `revenueos-fi`.
     - **The effect.** `need_state` passes on the other stack's env file. Then `pg-kill`, `sql` (superuser), `drop-s02-roles` and `down` (volume removed: the label matches) act on that parallel QA stack.
     - **The fix, in both scripts.** Refuse a project with any `-s02` segment. In `need_state`, also require that the env file's first line is the `s02_scratch.sh` header.
   - **Freezing.** No freeze is needed now. After the SR-104 fix I re-check only the fix lines against these two hashes.

Next finding ID: SR-105.

## 20. Re-check of SR-104, and the owner URL in `fi_stack.sh run`, 2026-12-25

1. **SR-104 is closed.** Checked against `s02_scratch.sh` `390cc4dd4d0b` and `fi_stack.sh` `8f22ed375620`.
   - **The -s02 refusal.** Both scripts refuse `revenueos-fi-s02`, `revenueos-fi-x-s02` and `revenueos-fi-s02-x` before any Docker call. `revenueos-fi-s02x` is still allowed, and cannot collide, because every scratch name ends in `-s02`.
   - **The header check.** A foreign env file is refused by `down` and `pg-kill` ("not written by s02_scratch.sh").
   - **`down` after a half-finished `up`.** I ran this with my own unused name. When the state directory existed without an env file, or the env file had the header but no container existed, `down` reported containers=0 and volumes=0 and left nothing behind.
   - **One remaining case, accepted (no finding).** If `up` dies after creating the env file but before writing its first line, `down` refuses. At that point no container or volume exists yet, so the result is a refusal, not damage. QA removes `build/fi/<project>-s02` by hand.
2. **The owner URL in `fi_stack.sh run`: approved as QA proposes, `export REVENUEOS_MIGRATION_DATABASE_URL="$(mig_url)"`.** No stripping fixture is needed, and nothing proves less. Every process that tests start builds its environment from a list, so none inherits the URL:
   - the API is started with `env -i` and an explicit list;
   - the relay and purge bench (`tests/security/_relay.py`) passes only PATH, HOME and LANG plus its own strings;
   - `_proc.boot_env` passes only the token settings and `REVENUEOS_MIGRATION_DB_ROLE`;
   - the superuser-guard children strip every `*DATABASE_URL`;
   - `s02_scratch.sh migrate` uses `env -i`.

   **No test relies on its absence.** The only "absent" case, Q6 `app-role-owns-tables`, sets UNSET itself, and the relay's other-URL cases set their values explicitly. The relay and purge URLs are already exported the same way.

   **Conditions.**
   - Test code opens the URL only in `tests/throwaway`, after `_throwaway_guard` and the loopback-port check. `guard_dsn` keeps refusing the owner everywhere else.
   - Q6 `app-url-is-migration-url` now runs in gate mode, and must pass there.

Next finding ID: SR-105.

## 21. Pre-commit review of S02-T6 (QA's final tests) and the gate changes, 2026-12-25

**Verdict: approved to commit.** This covers QA's 38 files, which are unchanged from the list the coordinator sent (`files_before.sha`, sha256 `03d088fb6e42`; all 38 still match). It also covers the coordinator's changes:

| File | sha256 (first 12) |
|---|---|
| `check_gate_report.py` | `1d17f329faf8` |
| `test_gate_report.py` | `9c8ea4c8f56d` |
| `gate-s01.sh` | `7bb7eefb560d` |
| `Makefile` | `d2ab568f4c88` |
| `gate-a07.sh` | `44f02c4e0330` |
| `apps/api/tests/test_keys_and_guard.py` | `ae8badf66222` |

### 21.1 How I checked

- **A copy of the product.** I copied the tree to my scratch directory and gave it its own environment and test environment (`uv`, offline). The stack was my own `fi_stack.sh` project `revenueos-fi-rv1`, on my own ports.
- **Baseline.** The nine S02 modules under `tests/security` gave 263 passed. The two that did not pass fail only because of the fi environment: there is no seed command, and the faulty API is running. Both pass in gate-s01.
- **Logs read.** gate-s01: 1706 passed, 3 excluded, 0 violations. gate-fi: 129 passed.
- **Clean-up.** The stack, its scratch cluster and the copy are removed, with 0 containers and 0 volumes left.

### 21.2 Each risky row turns red when its control is broken

Every mutation was made in the copy or on my own stack, one at a time, and undone afterwards.

| Row | Control broken | How the test failed |
|---|---|---|
| 10 | Inbox tenant policy `WITH CHECK (true)` | An inbox row of T_B was accepted |
| 01, 02 | Relay granted SELECT on `payload` | The catalog differs; `SELECT payload` was allowed |
| 04 | Both relay policies `true` | A published row was visible |
| 05 | `no_release` set to `true` | Release rowcount 1 |
| 06 | Receipt foreign key removed | A receipt with no inbox row was accepted |
| 11 | Both purge policies `true` | 97 rows deleted, not 4. Step B already refuses this mutation in a migration. |
| 23 (D-47) | Mixed-token check off | 202, not 401 (13 cases) |
| 26, 29 | Fingerprint compare removed | 200, not 409 |
| 30 | Terminal check off | 8 cells failed |
| 42 | Refusal-audit failure swallowed | 409, not 503 |
| 48 | Repeated claim conditions removed | 18 double wins in 200 rounds |
| 49 (K9) | Retry split removed | Good events were quarantined |
| A-07 widened to `domain_events` | Tenant policy `USING (true)` | `test_rls` failed: "124 rows visible without tenant context" |

After each case was undone, the tests were green again.

**One gap.** When I made the event read ignore the goal, the API answered 500 itself. So row 37's assertion that a leak is seen was not exercised. The control does fail closed.

**MUT rows.** My mutation parts of rows 01, 04, 05, 06, 11 and 48 are done by the table above. QA's own mutation halves pass in gate-fi.

### 21.3 Points 3 to 7, and the scan

3. **Nothing weakened in the S01 rows.**
   - Comparing HEAD with the new tree, no test node ID was lost: 1414 nodes before, 1826 now.
   - Collected per module, HEAD to now: `test_rls` 14→14, `test_db_roles` 4→12, `test_profile_safety` 242→245, `test_srq3` 4→16, `test_authn` 13→15.
   - **`test_rls`.** The only exception is `audit_log`, which is checked to be exactly 42501. The role-bound policies are exempted only when they match exactly.
   - **Row growth.** It now also counts `domain_events`, `consumer_inbox` and `audit_log`.
   - **SRQ-3.** The positive control is now the real `revenueos_app`, and `probe_app_free` is shown to be refused.
4. **The §20 conditions hold.**
   - Only `tests/throwaway` opens the owner URL, after `_throwaway_guard` and the port check.
   - Elsewhere the variable is a name, or a value handed to the API boot case.
5. **The relay and purge URLs in the main run cost no proof.**
   - The API is started with the app URL only. Every process that tests start builds its environment from an allowlist.
   - Rows 02 to 07 now run in gate-s01, rather than reporting BLOCKED.
   - `_no_secret_output` now also checks the relay and purge passwords.
6. **SR-105 (medium, before S02_GATE.md): gate-fi needs a floor.** It has no passed-count minimum and no per-module counts, so a dropped parametrization there would pass unnoticed. Pin a floor of 129 and per-module counts in `check_gate_report.py`, as gate-s01 has with 1706.
7. **Row 19: exit 2 is right.** The design (N-54) and the CLI treat bad lease settings as a configuration error: exit 2, `startup_refused:config:<VAR>`. My list's exit 3 is wrong for that one case.
   - The dependencies of rows 19 and 20 (S02-ratified §5, D-27), row 51 (the 3600 s limit, design §3.8) and row 54 (`LOG_KEYS`) now exist.
   - I correct the list in its own dated section.
8. **The inspector scan (gate-a07).** The final version is right: all of `apps/api`, plus `apps/workers/src` only.
   - The rule protects what can ship. The workers wheel packages only `src`, and that holds no inspector name.
   - The workers test kit uses the inspector on its own throwaway stack, as `tests/` does, so it stays unchanged.
   - In `test_keys_and_guard.py` the name is built from parts. That is acceptable: it is a refusal case, it follows the file's own superuser example, and it carries a comment. An exact allowance would only be needed if more such cases appear.

### 21.4 Still missing before S02_GATE.md

- **SR-105:** the gate-fi floor.
- **SR-100:** the app role pin in `env.py`. It is still open: `env.py` still reads `REVENUEOS_APP_DB_ROLE`.
- **My test list:** the dated correction section (row 19's exit code and the stale dependency notes of rows 19, 20, 51 and 54).
- **gate-a07 rerun.** I have not seen its result.
- **A gate-s01 and gate-fi run on the commit itself.**
- **The owner's human gate.**

Not blocking the gate: SR-102 and SR-103, which are due before the pilot profile. SR-101 is met: the direct-call cases pass in gate-fi.

Next finding ID: SR-106.

## 22. S02-T7, T8, row 37, T11 (D-52), the demo target and the performance baseline, 2026-12-25

One verdict per item. My mutation runs used copies and my own project names, after the performance measurement had ended. Every container, volume and copy of mine is removed.

1. **T7 (SR-105): approved, and SR-105 is closed.** Current bytes: `check_gate_report.py` `cdf16d9e49e6` and `test_gate_report.py` `954cd84b7ddd`. They replace the reviewed `77837a6e5499` and `585f2a57402d`; the only change is T11's counts.
   - The self-tests gave 73 passed.
   - **Evasion attempts on the real gate-fi JUnit:**
     - noticed: a removed case, a removal hidden by a case from another module, a duplicate, a moved case, and an extra case;
     - not noticed, as stated: a swap inside one module. Accepted, like SR-40.
2. **T8 (SR-100): approved, and SR-100 is closed.** Bytes: `env.py` `c7a8e62d8b9f`, `test_migrations_db.py` `1ec71b65ef62`.
   - `test_migrations_db.py` gave 64 passed on my own container.
   - The replaced cases stay covered. The tests show that every non-pinned role name is refused before connecting, without echoing a password, and changes nothing.
   - `target_role_missing` is still tested through relay and purge.
3. **Row 37 (`test_s02_tenant.py` `9e64e90821cd`): approved, and the §21.2 gap is closed.**
   - Module: 28 passed; the 1 error is the S01-SEC-08 setup refusal, caused by the fi faulty API.
   - A blind leak check (`return []`) turns the new test red.
   - **Product swap.** With the read's goal filter AND the page builder's own guard (`event_page.py`) both off, the read returned another goal's `goal.created` v1. The id check caught it, and 3 tests were red.
   - With one of the two off, the API answers 500 by itself.
4. **T11 (D-52): approved.** Bytes: `gate_exclusions.toml` `5d213513ce0d`, `revenueos_gate.py` `a7101747d546`, `test_gate_exclusions.py` `fb9d6c4d04a4`, `README.md` `937cfcaad5be`.
   - It matches my specification and the owner's §6 (`f2768e0`). `blocked_reason` is unchanged, the history is cited, and the one `stage` is "S02".
   - Self-tests: 54 passed.
   - **Mutation runs.** Each mutation below gave 1–2 red cases:

     | Mutation | Result |
     |---|---|
     | expiry at stage 2 | S02 record refused |
     | expiry at stage 4 | S03 record allowed |
     | S01 or S03 stage accepted | red |
     | D-52 check off | red |
     | top-level D-52 check off | red |
     | G5 check off | red |

   - Main floor: 1724 collected − 3 = 1721, which equals `S01_MIN_PASSED`.
   - **SR-106 (low, not blocking).** The expiry pattern `S(\d{2})_GATE\.md` misses `S3_GATE.md`, `s03_gate.md` and `S100_GATE.md`. This was already so for S01. Fail-closed would be any `S<digits>_GATE.md`, case-insensitive. Fix it before S03.
5. **The Q-173 status line (ADR_QUESTIONS.md `4899486cc32a`): right.** It is appended, and the row is unchanged.
6. **The `demo-s02` target: approved.** It only calls `infra/local/demo-s02.sh`, which I review when it arrives.
7. **The performance baseline: approved.** Bytes: `baseline.py` `9df29d90b555`, `BASELINE.md` `490c270d58b3`, `raw.json` `9ef37602850b`.
   - **Its own stack only.** It runs on its own stack `revenueos-fi-perf`, through each tree's `fi_stack.sh`, and `down` runs in a `finally`. Its SQL goes only into that stack's own container.
   - **Passwords.** They come from the mode-600 `compose.env` and go only into the environments of the child processes it starts. The logs stay in the state directory, which `down` removes. `raw.json` contains no DSN.
   - **The gate.** Nothing gate-related is added: no `test_*.py`, and no gate, Makefile target or CI job calls it.
   - **The claims.** I checked them against `raw.json`: the POST medians, the drain rate of 74.6–89.9 per second, the delay maximum of about 1.02 s, and that `disturbed_by` is empty in all 10 rows. The cause given for the delay, the 1 s poll interval, is labelled as an inference that fits the data.
8. **The test list: corrected** (v1.1, appended).

**Ready to commit:**
- one commit: T7 together with T11 (they share `check_gate_report.py` and `test_gate_report.py`);
- T8;
- row 37;
- the test list;
- the Q-173 status line;
- the `demo-s02` target;
- the baseline.

**Still open before S02_GATE.md:**
- the gate runs on that commit;
- the demo script (T9);
- the human gate.

Next finding ID: SR-107.

## 23. S02-T9: the owner's S02 demo (`infra/local/demo-s02.sh` `2a7e6c96ea0e`, Makefile `d03e6182ca3e`), 2026-12-25

Verdict: **approved for the owner's gate demo**, with one low finding. The coordinator's gate runs had ended (gate-s01, gate-fi and gate-a07, rc 0 each) before I started. I ran on a tree copy with its own `.venv`; the only change was the project name `revenueos-demo-s02-rv`. That copy is removed. No container or network of mine is left. `revenueos-local-postgres-1` was not restarted (started 12:00:07Z).

1. **Unchanged run: PASS.** 33 of 33 checks passed, the operator check found 0 findings with exit code 0, and the superuser audit was ok. The clean-up removed the project, and `stack.env` is gone.
2. **Isolation: right.**
   - The script unsets every `REVENUEOS_`, `COMPOSE_`, `POSTGRES_` and `PG` variable it inherits.
   - It uses one fixed project with the in-memory gate overlay. It refuses to start while that project exists, and picks free loopback ports outside the ports of the shared stacks.
   - Every compose call, `down --remove-orphans`, `project_left` and the printed command name only `-p revenueos-demo-s02`. The operator scripts get that project through `COMPOSE_PROJECT_NAME`.
   - The demo container's own log shows all 12 superuser sessions on its own socket.
3. **The handling of passwords is right.**
   - Six are generated per run (`demo-` followed by 40 hex characters). Three are in `stack.env`, written under umask 077 and deleted by `finish`; the other three live only in child environments.
   - After the run I searched the console output and every file in `build/demo-s02/` for that password pattern and for a DSN with a password: none was found.
   - `seed.env`, which stays behind, holds only the synthetic tenant ids (mode 600).
4. **Superuser use and the audit: right.**
   - The superuser is used only in the four recorded windows (step A, step B, inspector, check-events) and at container init.
   - The audit read the demo container's own log: 31 connections, the positive control of 5 app TCP sessions, and 0 violations.
   - **Cosmetic.** The audit's count per window gives the 3 inspector sessions to `s02-step-b`. The windows are 0.58 s apart, within the 1 s slack of the S01 tool, and the first matching window wins. The verdict is not affected.
5. **Expected values: written by hand, and the sentences are true.**
   - Every expected value is a fixed string, and `ALL_CHECKS` requires all 33 checks.
   - Checks 3.2 and 5.x compare two answers with each other; no expected value is derived from an answer.
   - The counts are right: 7 events (3+2+2) and 9 audit records (10 commands; the replayed command adds none).
   - Note 2.4 states D-45: no resume succeeds in S02.
   - Step 8 shows the kill point in effect: the event is not marked as delivered and has 1 inbox row. The rerun delivers it once, and it still has 1 inbox row.
6. **Broken copy: FAIL, as required.** In the copy, the API wrote no audit record for `goal_not_found` refusals, which hides cross-tenant probes. The demo then reported "31 as expected, 2 different" (6.1 and 6.2, 7 records instead of 9) and `DEMO RESULT: FAIL`, exit 1.
   - My first attempt used the HTTP error code `not_found` instead of the internal reason, so it changed nothing and the demo passed. That was my error, not the demo's.
7. **SR-107 (low, not blocking): a Ctrl-C during an operator step is lost.**
   - I sent SIGINT to the demo's process group during the inspector step. The `date` that closes the window was killed, but bash did not exit, and the demo ran to its end.
   - The window line had no end time, so the audit refused the windows file. The run ended with `DEMO RESULT: FAIL` after a complete clean-up, so it fails closed, but the owner's Ctrl-C was not obeyed.
   - Fix: in `operator()`, treat an empty or failed timestamp as a failure and stop.
8. **Known limits, not checked by me:** after kill -9 the stack and `stack.env` remain until the printed command is run; the script has not been tested on WSL; shellcheck has not been run.

Next finding ID: SR-108.

## 24. Scan false alarm, S02-T13 (SR-106) and README.md, 2026-12-25

1. **The scan-secrets alarm was false.**
   - The flagged text was the bold §23 heading of item 3: the plural word for passwords, a colon, then "right". The rule `revenueos-password-assignment` read "right" as a password value. No secret was involved.
   - I changed the heading wording only (§23 was not yet committed), without an allowlist entry. `make scan-secrets` now gives rc 0 and PASS.
2. **T13 approved; SR-106 is closed.** Bytes: `revenueos_gate.py` `bd476a9f3996`, `test_gate_exclusions.py` `2c232f2fe9b1`, `check_gate_report.py` `4cf009d85dea`, `test_gate_report.py` `62f04825168e`.
   - Self-tests: 161 passed. Main floor: 1758 collected − 3 = 1755, which equals `S01_MIN_PASSED`.
   - **Refused, as required:** `s3_gate.md`, `S100_GATE.md`, `S03-GATE.md`, `S03GATE.md`, fullwidth and Arabic-Indic digits, `ſ03`, Cyrillic `Ѕ03`, `GATE_S03.md` and `S3.0_GATE.md`.
   - **Accepted, as required:** every current name in `docs/evidence` and the expected S02 names (`S02_GATE.md` and `s02_gate_<sha>/`).
3. **SR-108 (low, not blocking): two ways around the check, plus mistaken refusals.**
   - Around: a record nested in a subdirectory (`docs/evidence/s03_owner/S03_GATE.md`; only the top level is read), and a Cyrillic `А` inside "GATE".
   - Fix: check names recursively, and refuse any non-ASCII name in `docs/evidence`.
   - Mistaken refusals: `gate-fi.log`, `gate_logs` and `fi_gate_s02.log` would be refused. Name S02 evidence directories `s02_gate_*`.
4. **README.md (`137331d7c0b1`): true, with one wording change.**
   - "Built", "not signed off and not merged into `main`", "gate evidence and owner's decision still to come", "resume refused until S03 (D-45)" and `make demo-s02` are all true.
   - "Security-reviewed" is not yet true: the SR-107 fix still has to be reviewed. Say "security review nearly complete" until then.
   - "Survives crashes" is backed by demo step 8 and the crash tests.

Next finding ID: SR-109.

## 25. S02-T15: role memberships (`roles.py` `68bec11c01c4`, `env.py` `0f1010a8aff0`, `s02-operator.sh` `a5976bfb55dc`, tests `f683b456e7bf` / `ccb962150a1f`, design `aad6a40cd5ce`), 2026-12-25

All probes ran on my own container, which is removed. The T15 persistence tests (`test_s02_roles_db.py`, `test_unit.py`, `test_migrations_db.py`) gave 223 passed there.

1. **Three faults: issued and closed.** I agree with all three, and each is closed in the reviewed bytes.

   | ID | Severity | Fault | Probe |
   |---|---|---|---|
   | SR-109 | medium | The migration accepted a target that is a member of the owner. | The migration now refuses relay as a direct member of the owner, purge as a member WITH INHERIT FALSE and SET FALSE, and app through an intermediate role. It also refuses app as a member of relay. |
   | SR-110 | medium | Step B had the same gap for purge. | Covered by the new tests. |
   | SR-111 | medium | Step A did not remove a membership granted by another role. | A membership granted by the owner via ADMIN OPTION was gone after step A. A dependent grant made by relay stops step A with exit 1 (fail closed). |

2. **SR-112 (medium, open; fix before S02_GATE.md): the same gap in `tests/fixtures/create_inspector_role.sh`.**
   - Its `REVOKE` has no `GRANTED BY`. A grant of `revenueos_owner` to the inspector, made by another role with ADMIN OPTION, survived with only a WARNING, and the script ended with exit 0 and the message "provisioned … read-only". The script's own report showed memberships 1.
   - With that membership the BYPASSRLS inspector can `SET ROLE revenueos_owner` and switch off forced row security on `goals`. I showed this and rolled it back.
   - Fix: use `GRANTED BY` for each grantor, also remove the memberships other roles hold in the inspector role, and fail unless 0 memberships remain.
3. **SR-113 (low): the narrower target check is not right.**
   - REPLICATION alone can read the whole cluster around RLS, and ownership of a table, schema or database gives power over the tables.
   - Every target must pass what its start check passes: reuse `runtime_role_problems` without its migration-role parts. It costs nothing, because such a role cannot start anyway.
   - Add the other direction: no role may be a member of app, relay or purge. Today only step A removes such memberships, and only for relay and purge; P2c showed a login role in relay passing the migration.
4. **Accepted residual: a membership granted between check and grant.** Only a superuser or a holder of ADMIN on the owner can grant it, and every start check is the real line. The blank-cluster init creates its roles with no memberships.

Next finding ID: SR-114.

## 26. The SR-107 fix: the whole demo again (`infra/local/demo-s02.sh` `679ad83f92b3`, `infra/local/README.md` `dcef1dee8aff`), 2026-12-25

**Verdict: approved, and SR-107 is closed.** One low finding remains, SR-114.

I ran every check on a copy with its own project name `revenueos-demo-s02-rv`. The copy is removed.

1. **My SR-107 case was a background start.** I started the demo with `(setsid … &)` from a script, so it began with Ctrl-C ignored. The fix re-execs with Ctrl-C restored.
2. **Results of the runs:**

   | Run | Result | Left over |
   |---|---|---|
   | Unchanged | PASS, 33 of 33 | nothing |
   | Background start, then Ctrl-C | `FAIL (interrupted …)` after 3.8 s | nothing |
   | Inner process killed with kill -9 | FAIL | nothing; the API was also gone |

3. **The outer process cannot report PASS unless the inner one ran to the end with exit 0.** It reports only the exit status of `wait`, and a killed inner process gives 137.
   - `setsid` does not fork in this setting: I checked twice, and the inner process is the session leader each time, so the kill reaches its whole session.
   - Clean-up still runs only `-p` on its own project, and only when the `started` file names this outer process.
   - The audit has not changed. It now also has both times of every operator step, and a missing time stops the demo.
4. **Ubuntu 22.04** (util-linux 2.37.2, tested in an `ubuntu:22.04` container): `setpriv --pdeathsig KILL`, `setsid --wait` and `flock` all work.
5. **SR-114 (low): after kill -9 of the outer process, the inner one goes on.** It ran the whole demo with no result line and left the stack and `stack.env` behind. The printed `docker compose -p … down`, run from the repository root, removed everything.
   - Fix: give the inner process `setpriv --pdeathsig TERM`, or have it check for its outer process, and have the next start remove `stack.env`. It does that already (`rm -f "$ART"/*.env`).
6. **The README section is right and can be followed.** Two small points:
   - "pausing, resuming and cancelling": the demo shows that resuming is refused until S03, and the text should say so.
   - The `stack.env` left after a hard stop holds generated test passwords. The next run deletes it.

## 27. S02-T16: the SR-112 and SR-113 fixes (`roles.py` `c91a19b3f02c`, `s02-operator.sh` `1291992509c7`, `create_inspector_role.sh` `a4529bd4b843`, tests `25f496bb3711` / `208ca9bac379`, design `33b268593661`), 2026-12-25

**Verdict: approved; SR-112 and SR-113 are closed.** The persistence tests gave 281 passed on my own container, which is removed.

1. **Probes of the migration and step A:**
   - The migration now refuses a role that has a member (`has_members`), purge with REPLICATION, relay owning a table, and app with CREATEDB.
   - For a grant that relay passed on, step A prints the exact `REVOKE … GRANTED BY revenueos_relay` statement and changes nothing. After that statement was run, step A succeeded with 0 memberships.
2. **Probes of the inspector script:**
   - It removed an owner membership granted by another role, and a member of the inspector role, ending with 0 memberships.
   - For a grant the inspector passed on, it stops with exit 3 and changes nothing.
3. **Re-running the inspector script while the probe roles exist.**
   - It removes `probe_mid` from the inspector role. S01-SEC-20 cannot then pass for the wrong reason: `test_probe_roles.py` and `test_profile_safety.py` check the chain itself (a BYPASSRLS role at depth 2), so the row goes red.
   - The gate always provisions the inspector before the probe roles.
4. **The managed PostgreSQL ≥ 16 creator membership.** This is not a finding today. It is a question for the register (next free ID), to be answered before the first cloud stage, because it decides between a different role setup and a ruled exception. Keep the design note.
5. **`create_probe_roles.sh` and the inspector step of `s02_scratch.sh`.** They are acceptable on throwaway blank clusters, where every role is created fresh, and for the probe roles the membership is the point. They must not run against the shared local stack.

Next finding ID: SR-115.

## 28. S02-T14: row coverage (QA files `bffc66032a92` `ce7e6f5e1eee` `1f118e6a9d70` `7448a9d0e8b6` `90de3cb017cc` `f65b5c250d62` `cdd748173a93`; map `309efe8456aa`; counts `check_gate_report.py` `f1da3d6fe3d3`, `test_gate_report.py` `b261d78fc6fd`), 2026-12-25

**Verdict:** approved. The map's claim holds for the 13 rows I checked, and the counts are right.

All test runs were on a copy with my own fi stack `revenueos-fi-rv2`, which is removed, as is the copy.

1. **Rows checked against the row text.**
   - Row 17: equal versions per goal, outbox equals ledger, 0 sequences, and three kinds of damage detected.
   - Row 19:
     - every listed start case, each with exit 3 and stderr equal to the one line, so no value is echoed;
     - the relay faults: BYPASSRLS, a membership, ownership, an extra grant, and the receipt FK and CHECK each missing or not validated;
     - 0 or 2 consumers, and the lease settings.
   - Row 31: `planning` and `running` give 200; `awaiting_approval` and `blocked` give 409; a double pause gives 200 with no event; the corrupt values are NULL, `failed`, `cancelled` and `Planning`.
   - Row 32: ages of 1, 7.01 and 8 days in gate-s01. The fi test uses exactly 7 days and an API clock ±30 days.
   - Row 34: see item 3.
   - Row 40: the order is written out by hand; the adjacent pairs, the 429 and the two 405s; the S01 pins are widened.
   - Row 47: see item 2.
   - Row 49: K1 to K14 as mapped, a 20 ms lease, and exit 4 against a live lease.
   - Row 57: `make scan-secrets` PASS. The allowlist and baseline last changed in `98d0a8a`, before the S01 gate, and the relay and purge DSNs in `.env.example` are `example-*`.
   - Rows 58 to 62: deferred, with the same due points as the test list.
2. **Product mutations: every one turned its tests red.** Before them, the target modules gave 93 passed.

   | Mutation | Part | Result |
   |---|---|---|
   | Resume allowed from `accepted` | exit line, invalid transition | red (got 500 instead of 409) |
   | Dispatcher inbox dedupe removed | exit line, dedupe | 8 effects instead of 1 |
   | Outbox payload differs from the ledger | row 17 | red at the history comparison |
   | No event for `goal.cancelled` | row 17 | red (500) |
   | Dispatcher goal check removed | row 47 | the "pair that does not belong together" test is red |

   Two mutations were first stopped by a database rule, which showed as a 500; the tests were red all the same. The copy was byte-equal to the tree afterwards.
3. **Row 34: searching only the values is enough.**
   - The response is searched for the field's name in every case.
   - In the audit record and the log, `tenant_id`, `status` and `actor_type` are legitimate member names, so the proof is the unique sentinel value (`sec-…`, `…ff`), which is searched in the response, the whole audit record and the API log.
   - `note` and `previous_state` are also searched by name.
4. **Counts.**
   - Collection gives 1761 − 3 = 1758, which equals `S01_MIN_PASSED`, and 153, which equals `FI_MIN_PASSED`. The per-module counts are 33, 18 and 65.
   - `test_gate_report.py`: 73 passed.

**No new finding.** Next finding ID: SR-115.

## 29. Independent gate run on `0dd9632`, the coordinator's logs, and open findings, 2026-12-25

1. **My own run: all PASS.**
   - **Set-up.** I made my own git worktree at `0dd963257351cfbe94922418587c34e61cadc891` and ran `make bootstrap` there, offline.
     - It had its own `infra/local/.env`, generated from `.env.example` with fresh random passwords, mode 600, and later shredded.
     - Ports were free and random. I changed only two project names: `run-with-env.sh` uses `revenueos-gate-rv` and `gate-fi.sh` uses `revenueos-fi-rv3`, one line each.
   - **Order.** gate-s01, then gate-a07, then gate-fi on its own.

     | Gate | Result |
     |---|---|
     | gate-s01 | PASS: 1758 passed, 3 EXCLUDED, compensating control 4 tests / 5 testcases, floor 1758 ≥ 1758 in 52 modules, audit 8809 connections and 0 violations |
     | gate-a07 | PASS: 14 passed, audit 0 violations |
     | gate-fi | PASS: 153 passed, floor 153 ≥ 153 with 8 pinned modules |
     | `make scan-secrets` | PASS, with the pinned gitleaks 8.30.1 binary of the main checkout |

   - **Clean-up.** The worktree and both of my stacks are removed.
2. **The coordinator's logs match their claims.** The s01 and fi logs show commit `0dd9632`.
   - s01: 1758 passed, 3 EXCLUDED, floor 1758 in 52 modules, audit 0 violations.
   - a07: 14 passed, 0 violations. It prints no commit line, and neither did mine.
   - fi: 153 passed, floor 153.
   - **The pinned floors are the reviewed ones** (§28): `S01_MIN_PASSED` 1758, 52 modules; `FI_MIN_PASSED` 153 = sum(`FI_MODULE_CASES`), with 33, 18 and 65 for the S02 modules.
3. **Correction to my last report: SR-106 is closed** (§24, T13). It is not open.
4. **Findings from SR-64 on that are open or accepted.** Every other ID from SR-64 to SR-114 is closed in this record. SR-87 and SR-93 were closed by owner actions: the coordinator read back the protect-main setting, and the tag `audit/frozen-manifest-7dccbfd` → `7dccbfd` is present locally.

   | Finding | State | Due |
   |---|---|---|
   | SR-75 | accepted (row 59) | first non-local deployment |
   | SR-83 | accepted (row 58) | first non-local deployment |
   | SR-82 | residual (row 61) | before a pilot with more than one real tenant |
   | SR-84 limit (one receipt per consumer), SR-85 item 2 (monitor outside the relay) | deferred (row 62) | before S03 |
   | SR-102, SR-103 | open, low | before the pilot profile |
   | SR-108 | open, low | before S03 |
   | SR-114 | open, low | before the demo is used again |

5. **Nothing from security blocks the owner's decision.**
   - The gate record must list the table above.
   - It must carry the D-45 sentence: resume succeeds on fixture goals only.
   - It must record the hashes of the exclusion file and `revenueos_gate.py`, as in SR-40.
   - I will review the draft.

Next finding ID: SR-115.

## 30. The draft gate record `S02_GATE.md` and its two evidence folders, 2026-12-25

**Verdict: approved to commit once changes (a) and (b) below are made.** I recommend (c) and (d), and (e) is optional. Nothing here blocks the owner's decision. I did not edit `S02_GATE.md`.

1. **The numbers match the logs.**
   - **Checksums.** `sha256sum -c` passes for all 12 files in `s02_gate_0dd9632/` and both files in `s02_owner_demo/`, and the folder holds no file outside `SHA256SUMS`. The three gate logs are byte-identical to the ones I compared in §29.
   - **G1 to G6.** Every figure is in its log:
     - G1: 1758 passed, 3 excluded, 52 modules, 0 violations.
     - G2: 153 passed, 8 pinned modules.
     - G3: 14 passed, 0 violations.
     - G4, `test.log`: 1826, 354, 1134 and 101 passed; the QA suite 884 passed and 1030 skipped; "all suites passed".
     - G5: the scan, lint and typecheck lines.
     - G6, the demo: 33 checks as expected, 0 different; `check-events` 0 findings, exit 0.
   - **Other claims.**
     - The state table has 30 cells (21 + 9 PASSED).
     - The §8 hashes equal the files at `0dd9632`. The two compensating-control files last changed in `98d0a8a`.
     - §5 matches my §29.
     - Hosted CI is shown as NOT RUN in the status line, in §3 and in §6.
   - **One claim has no log:** "no uncommitted file before and after the runs".
     - The secret scan read 449 files, which is exactly the number of files the commit tracks. So no untracked file was present, but a changed tracked file would not show there.
     - Only gate-s01 and gate-fi print the commit. See change (a).
2. **Section 7 is complete and correct.** It has every row of my §29 table. Its plain descriptions match SR-75, SR-82, SR-83, SR-84, SR-85 item 2, SR-102, SR-103, SR-108 and SR-114 as issued, and rows 58 to 62 match the test list §7.
   - **SR-114:** I agree with "before the demo is used again after this gate". The owner's run 3 ended with its clean-up line.
   - **The Docker message:** the §7 sentence is right, but the cause is in the demo script, not in `need_docker`.
     - The message comes from `demo-s02.sh` line 184, which runs `docker info` and discards its error.
     - `need_docker` passes, because `docker compose version` does not contact the daemon.
     - I add this to the scope of SR-114: the fix must print Docker's own error, so that a permission problem is not reported as an unreachable daemon.
3. **Section 9 is right.**
   - The condition is in the owner's words from `S01_GATE.md` (SR-54, SR-63), and it is stated as not met.
   - Every box and the name and date fields are blank. Nothing reads as the owner's decision.
   - I read the state back with `gh api` (read-only), and it is as written:
     - The sessions use the owner's account, which has admin rights.
     - The second account has the Write role and no admin rights.
     - `protect-main` requires 0 approvals and the two checks named in §6.
   - The second account's login appears in no committed file yet, and the repository is public. See change (b).
4. **The owner's demo folder is consistent.**
   - **Run 3** differs from the orchestrator's `demo-s02.log` only in the two random port numbers. It runs from the first demo line to the result line, with no prompt line, host name or user name.
   - **Run 1** holds the two lines that the demo and make print at `0dd9632`. Makefile line 276 is the `demo-s02` recipe.
   - See (c).
5. **ROWS.md and `check_rows.py` are right.**
   - **ROWS.md.** Compared with the QA source (`309efe8456aa`), only four places differ: the basis paragraph, row 57, section 6 and the last sentence of the §7 intro. Each new text is true, apart from the word "clean" (see (a)).
   - **`check_rows.py`.**
     - Code: standard-library imports, one per line; one `noqa: S314` with its reason; the default rows file is the `ROWS.md` beside the script. ruff passes.
     - On the JUnit files in `build/`, it printed "502 testcase IDs and 188 table entries checked, 0 problem(s)" and exited 0. The start times of those files, 15:59:02 and 16:06:19, match the logs.
     - Two broken copies, one with a test marked failed and one with a test removed, each gave exit 1.
   - See (d).
6. **No secret or personal detail, apart from (b).**
   - `make scan-secrets`: rc 0, PASS, 466 files, which is the 449 plus the 17 new ones.
   - The new files hold no connection string, password, e-mail address or non-loopback address.
   - `/home/user/crm` is this sandbox's path, as in the S01 evidence.
7. **FROZEN.toml is right.**
   - Only the two append-only records moved, both to `0dd9632`:
     - this file: 174253 bytes, `0a9db548…`;
     - `ADR_QUESTIONS.md`: 109215 bytes, `d79f375e…`.
   - Both entries equal the files at the commit, and they equal the leading bytes of the working tree.
   - All five append-only prefixes check.
8. **One file had no hash in my reviews:** `infra/local/README.md` at `0dd9632` (`0635820e59ed`).
   - I read its diff since `62066a3` now. The S02 demo section and the new step 3 sentence are true.
   - Approved.

**Changes to make (the orchestrator makes them):**
- **(a) Required.**
  - In the §1 table, "Commit under test" row: replace "no uncommitted file before and after the runs" with "the gate-s01 and gate-fi logs print this commit; the secret scan read 449 files, the number the commit tracks (no untracked file)".
  - If the orchestrator did run `git status` before and after the runs, it may keep the claim instead, with "(the orchestrator's `git status`, not logged)" added.
  - In the ROWS.md basis paragraph, change "the clean commit" to "the commit" in the same way, then regenerate `SHA256SUMS`.
- **(b) Required.** In §9, replace "[second account's login] has write access and is not an administrator" with "a second GitHub account for the agent sessions has the Write role and no admin rights (read back by the security reviewer with `gh api`, read-only)".
- **(c) Recommended, in §2.1.**
  - After "The output is what the owner pasted;", insert "the shell prompt lines are left out. Who ran it, and on which machine, is the owner's statement; the owner confirms it in §9.".
  - After "the terminal had no permission to use it", add "(the owner's account; the output does not say so)".
- **(d) Recommended, in §3.** After the `check_rows.py` sentence, add "The JUnit files are not committed: `build/gate-s01/s01-gate-junit.xml` sha256 `71b2a54652b06fd36a49779d602093c875abe69377c3270198a94975314d1c5e`, `build/gate-fi/fi-junit.xml` sha256 `65399d12c39d545558b52524658da69453993cea10005ceb7ec9f3c6eed9594a`."
- **(e) Optional.** For the S02-SEC-60 row in §7, use "Database changes in two steps (expand, then contract), so the old API keeps working during a migration".

Next finding ID: SR-115.

## 31. Gate record §10 (teach-back), FROZEN.toml after `8fb61b2`, and the approval settings for `main`, 2026-12-25

**Verdict: both uncommitted changes are approved to commit.**

1. **§10, the teach-back: right.**
   - The three answers are word for word what the owner wrote. The orchestrator's note is marked as the orchestrator's.
   - **The note is technically right:**
     - Answer 1 matches D-45 and demo step 2.4. The resume command is built and is tested on fixture goals. It is refused for real goals only because nothing starts work on a goal before S03.
     - Answer 3 matches the design. The inbox key is `(tenant_id, consumer, event_id)` with `ON CONFLICT DO NOTHING`, and steps 8.3 to 8.5 show one inbox row per event.
     - Answer 2 matches demo step 5: the answer for another tenant's goal is the same 404 as for a goal that does not exist.
   - **Optional precision for the note:** "Isolation itself comes from row-level security; the 404 keeps the answer from revealing that the goal exists. At database level, row counts per table stay visible to every role (SR-82, §7)."
   - **Nothing reads as a signature.** §10 says that it signs nothing, and every box in §9 stays blank.
2. **FROZEN.toml: right.**
   - **Closed directories.** The two directories are added as closed directories. One frozen entry per file: 13 files and 3 files, with no file missing and none extra.
   - **Frozen entries.** Every frozen sha256 equals the file at `8fb61b2` and the file in the working tree.
   - **The prefix of this file.** It moved to `8fb61b2`: 183880 bytes, `b9845897…`. That equals the committed file, and it equals the leading bytes of the working tree with this section.
   - **The commit.** `8fb61b2` changes only files under `docs/`, and the second account's login appears nowhere in it or in the working files.
3. **The approval settings for `main`.** What the `pull_request` rule holds now, read back with `gh api` (read-only):
   - 0 approvals;
   - `dismiss_stale_reviews_on_push` false;
   - `require_last_push_approval` false;
   - `require_code_owner_review` false;
   - `require_extra_approval_for_unattributed_changes` true.

   My recommendations:
   - **(a) Needed for the SR-54 condition: dismiss stale approvals, require approval of the last push, or both.**
     - With neither, the agent account can push new commits after the owner's approval, then merge them with its Write role. "`main` requires my approval" would then not cover what is merged.
     - Either setting closes this. **I recommend both.**
     - The only cost: when the owner makes the last push to a PR, the owner cannot approve that push. Someone else must, or the agent account must push last.
   - **(b) SR-63: already done on this branch; only `main` lacks it.** (Corrected in place before commit. My first text said `/.github/` was missing, because I read only the first lines of the file.)
     - At HEAD, `.github/CODEOWNERS` lists `/.github/workflows/`, `/.github/scripts/` and `/.github/CODEOWNERS` (since `2b9f2cb`). `origin/main` lists only `/.github/CODEOWNERS` of the three.
     - GitHub reads CODEOWNERS from the base branch. So the S02 PR is judged by `main`'s shorter list, and its `ci.yml` changes need no code owner.
     - **This gap is harmless for the S02 PR, provided that:**
       - the PR is opened by the agent account, because an author cannot approve their own PR, so the one required approval must come from another account with write access;
       - the owner is the only other such account (the coordinator's statement; the proxy refuses the collaborator list to me);
       - (a) is set, so the approval covers the final head;
       - (e) is off, so no workflow token can approve.
     - If the PR were opened from the owner's account, the agent account could approve it, and nothing in `main`'s list would stop that.
     - Until the S02 merge brings the longer list to `main`, the per-head `ci.yml` diff check in each review stays (SR-63).
   - **(c) Advisable: a catch-all line `* @ramachandran-007` as the first entry of CODEOWNERS** (later lines still win for their paths).
     - The Write role can approve another person's PR. For files outside CODEOWNERS, the agent account's approval would therefore satisfy "1 approval" on any PR it did not author.
     - With the catch-all line and code-owner review, every merge needs the owner's approval.
     - **Checked:** the uncommitted change adds `*` with `@ramachandran-007` as the first entry, after the header comments, with a comment saying why it must stay first. All later lines name the same owner, so last-match-wins changes nothing.
     - It takes effect for PRs only once it is on `main`, so it does not cover the S02 PR itself; see (b).
   - **(d) The condition itself.** None of this holds while the sessions use the owner's admin account. An admin can edit or bypass the ruleset.
     - The sessions must move to the second account before these settings mean anything.
     - The bypass list should not include that account.
   - **(e) BLOCKED here:** the setting "Allow GitHub Actions to create and approve pull requests".
     - The proxy refuses the Actions settings path to this session, so I could not read it.
     - The owner should check that it is off. Otherwise a workflow token could give the approval.
   - **(f) `require_extra_approval_for_unattributed_changes`: UNVERIFIED.**
     - I do not know this parameter from documentation.
     - The coordinator's web sources are mostly other projects' issues, not GitHub's own page. They say that it adds one approval when Copilot opens a PR that is not attributed to a person, and that it is on by default. They disagree on whether commit authors matter.
     - This branch's commits are authored as `Claude <noreply@anthropic.com>`. If GitHub counts those as unattributed, a repository with one human approver might be unable to merge them.
     - Before relying on it, the owner should look at what the draft PR's merge box asks for once the settings are saved.
4. **Gate record §10.1 and the "Local database" row in §9: right in substance, with one sentence to fix.**
   - **The source.** The owner's pasted output of `docker ps -a` and `docker volume ls`, both run under `sg docker`: both lists are empty.
   - **What that proves.** The local stack keeps its data in the named volume of project `revenueos-local` (`infra/local/docker-compose.yml`; `revenueos_local_pgdata` in the README). An empty volume list therefore means that there is no local database on the Docker daemon that terminal reaches.
   - **Change needed.** "A new one gets the S02 schema from the start" is not exact: a new local database still needs step A, `make migrate`, step B and the inspector script, in that order. Replace that sentence with: "A new one is set up with step A, `make migrate`, step B and the inspector script, in that order: `infra/local/README.md`, "S02 roles: operator steps"."
   - **Optional.** After "both lists were empty", add "(on the Docker daemon that terminal reaches)".
   - **The §9 row** "…, or none exists (§10.1)" is fine, and its box stays blank.

Next finding ID: SR-115.

## 32. Merge condition read back after the owner's GitHub changes, and gate record §9 and §11, 2026-12-25

I read the settings back with `gh api`, read-only, with this session's credential. I did not try to merge, approve or change anything.

1. **What I read back.**
   - **Account.** This session's login is the second account, not the owner's. On `Ramachandran-007/crm` it has pull, triage and push, and no maintain or admin.
   - **Rulesets.** Two, both active: `protect-main` (30478315, branch `refs/heads/main`) and `protect-audit-tags`. `rules/branches/main` returns only rules of 30478315:
     - deletion and non_fast_forward;
     - pull_request: 1 approval, `require_code_owner_review` true, `dismiss_stale_reviews_on_push` true, `require_last_push_approval` true, `require_extra_approval_for_unattributed_changes` true;
     - the two required checks, unchanged.
   - **Bypass.** `current_user_can_bypass` is "never". The list of bypass actors is not returned to this account, which is not an admin.
   - **State of `main`.** `main` is protected at `4b242b7`. No pull request is open.
2. **§11 matches what I read, with one point I cannot see: "no bypass actor".**
   - That can only be read with an admin credential. It holds if the orchestrator read it at 16:56 with the owner's account.
   - What I can confirm is the account's own state: it can never bypass.
3. **SR-54 is met for the S02 merge once two things are true:**
   - **The owner confirms that "Allow GitHub Actions to create and approve pull requests" is off.** With it on, a workflow token could give the one approval.
   - **The S02 pull request is opened by the second account.** No pull request is open now. One opened from the owner's account could be approved by the second account, because code-owner review on `main` covers only `main`'s short list.

   Also:
   - **The owner is the only other account with write access.** That is the orchestrator's statement; the collaborator list is refused to me.
   - **`require_extra_approval_for_unattributed_changes` stays UNVERIFIED** (§31 (f)). Look at the pull request's merge box.
4. **SR-63 is met for the S02 pull request on the same terms.** `main`'s CODEOWNERS does not list `/.github/workflows/`. A change to `ci.yml` in that pull request therefore needs one approval that is not the author's, and that can only be the owner's. It is met in full once the S02 merge brings the longer list and the catch-all line to `main`.
5. **One change to §9.** The new state sentence does not say whether the condition is met.
   - Replace "State: the settings are in place since 2026-12-25 (§11). One setting is still to be checked by the owner." with: "State: the settings are in place since 2026-12-25 (§11). **Met once the owner confirms that GitHub Actions cannot create or approve pull requests, and the S02 pull request is opened by the second account.**"
   - Optional in §11, in the row about `main`: after "no bypass actor", add "(read with the owner's account; for the second account `current_user_can_bypass` is never)". Do this only if the read was made with the owner's account.

Next finding ID: SR-115.

## 33. The hosted run on pull request 2 and the last text of the gate record, 2026-12-25

**Verdict: the record is approved to commit after the three text changes in item 6.** I read GitHub read-only. I did not merge, approve or change anything.

1. **The hosted logs match §12.**
   - **Checksums and run.** `sha256sum -c` passes for every file in `s02_gate_hosted_4d62b9b/`. `COMMIT` and `run.json` give head `4d62b9b5886c…`: run 51819086649, `pull_request`, attempt 1, 17:05:10 to 17:12:50Z, conclusion success.
   - **Checkout.** All seven job logs check out "12e2e38 Merge 4d62b9b… into 4b242b7b".
   - **Results**, each in its log:
     - 1758 passed, 3 excluded, in 301.50 s; floor 1758 ≥ 1758 in 52 modules; s01 report OK;
     - 153 passed in 389.99 s; floor OK;
     - 14 passed in 4.68 s;
     - 1826, 354, 1134 and 101 passed; QA 884 passed and 1030 skipped;
     - CI rows 542 passed;
     - frozen-records 72 records and 0 findings, against 7dccbfd; question-ids 0 findings;
     - secret-scan PASS; "No known vulnerabilities found" twice; ruff and mypy clean;
     - the three superuser audits each show 0 violations.
   - **On GitHub now.** The check runs of `4d62b9b` show all 7 jobs green. Pull request 2 is open and not a draft, from the branch to `main` at `4b242b7`. It was opened by this session's account, has no review yet, and its merge state is "blocked".
   - **No secret or personal detail in the logs.** I found no token pattern, private key, connection string, password assignment, e-mail address or non-loopback address, and not the second account's login. I ran no gitleaks scan here: the hosted secret-scan job runs on the next commit.
   - **Name rule.** The folder name does not trip the gate-record name rule.
2. **The status line and §3, §6, §9 and §11 are right.**
   - "Met" in §9 rests on two things: what I read in §32 and above, and the owner's report about the Actions setting, which I cannot read. The record says it is the owner's report, which is correct.
3. **"How S02 is signed" is sound for the human gate rule and for D-40, with two conditions.**
   - **Why it is sound.**
     - The approving review is a human act, made with the owner's own account.
     - Since §32, the session no longer holds that account, so the review is attributable to the owner.
     - The agent account cannot approve its own pull request.
     - The rule (1 approval, code owner for every file once on `main`, last-push approval, stale approvals dismissed) makes the review the only way to merge.
     - The gate record still holds the decision, as AGENTS.md asks. D-40 is not touched, because no frozen record changes.
   - **Condition 1, the outcomes.** The record must say how the three outcomes of the §9 table map to a review. See (b).
   - **Condition 2, recording the signature.**
     - The first commit after the merge, before any S03 work, records the review's ID, the reviewer's account, the commit it was given on and the time.
     - The same commit lists `S02_GATE.md` in FROZEN.toml as a signed gate, as for S00 and S01, and `s02_gate_hosted_4d62b9b/` as a closed directory, as for S01.
     - I check that commit against GitHub. S03 work on a branch may start once that commit exists and I have checked it.
     - The commit reaches `main` with the next pull request, which the owner approves.
   - **Why this order is enough.**
     - The decision is the owner's review on GitHub, which no agent can create. The commit only copies it, and I verify the copy.
     - Nothing of S03 reaches `main` without the owner approving a pull request that contains the record.
     - A later change to the record on the branch would also have to change FROZEN.toml. That shows in the diff, and `/docs/process/` needs the owner's review.
4. **"Who merges" claims no more than the owner wrote.**
   - The quoted words are verbatim.
   - The orchestrator's own limits are narrower than the words: it merges only what the owner has approved on GitHub with green checks, and it signs nothing.
   - The kickoff forbids merging "without separate approval". The owner's statement in the session is such an approval. AGENTS.md is unchanged.
   - Add one sentence on scope; see (c).
5. **The merge itself.** It must be a merge commit, not squash or rebase. That keeps `7dccbfd` and every evidence commit (`0dd9632`, `8fb61b2`, `4d62b9b`) in `main`'s history. At the moment of the merge, all of the following must be true:
   - The head is the last pushed commit, which is the one carrying this text.
   - All 7 jobs are green on it, not only the 2 required ones: secret-scan and gate-fi are not required.
   - The owner's account has an APPROVED review on exactly that commit, with no request for changes outstanding.
   - `main` is still at `4b242b7`. If it moved, rerun the checks on the new merge first: the strict up-to-date check is off.
   - The second account does the merge.
   - No force push and no tag change.

   Afterwards:
   - Check that the merge commit's second parent is the approved head.
   - Check that `audit/frozen-manifest-7dccbfd` still points at `7dccbfd`, and that `7dccbfd` is an ancestor of `main`.
6. **Changes before you commit.**
   - **(a) §12.** Replace "The checks run again on it, and the required ones must be green before the merge." with "The checks run again on it. All 7 jobs must be green on it, and the owner's approval must be given on it, before the merge."
   - **(b) §9, "How S02 is signed".** After "To refuse, the owner requests changes instead.", add "An approval whose text lists changes means APPROVED WITH CHANGES; those changes are made before S03 starts."
   - **(b), continued.** In the same paragraph, replace "The signature is recorded here in the first commit after the merge." with "The signature (review ID, reviewer, commit, time) is recorded here in the first commit after the merge, before any S03 work, and checked by the security reviewer against GitHub. That commit lists this file in FROZEN.toml as a signed gate. It reaches `main` with the next pull request, which the owner approves." (The orchestrator's wording, accepted before this section was committed.)
   - **(c) §12, "Who merges".** At the end, add "This covers pull requests, pushes and merges only. Everything else that AGENTS.md does not authorize stays as it is: no deployment, cloud resources, real messages or paid model spend."

Next finding ID: SR-115.

## 34. The recorded S02 signature, the merge and README, 2026-12-25

I read GitHub and git read-only.

**Verdict: the signature is recorded correctly in §13. One README wording change is needed (item 4). Before S03 starts I want to see the FROZEN.toml commit (item 5). New: SR-115 (item 3).**

1. **§13 matches GitHub.**
   - **The review.** Pull request 2 has one review: ID 6509372947, state APPROVED, given by the repository owner's account, not this session's. It was given on commit `889e44ff9a32…` at 2026-12-25T17:26:37Z, with an empty body.
   - **The commit approved.** `889e44f` has 7 check runs, all success.
   - **The merge.** It was made by this session's account at 17:26:57Z, as `219cacafb1f3…`.
   - **The status line and the §3 row ("§13, APPROVED")** are right.
2. **After the merge.**
   - **Parents.** `219caca` has two parents: `4b242b7` and `889e44f`. The second parent is the approved head.
   - **No change of its own.** Its tree equals that of `889e44f`, so the merge changed no file.
   - **`main`.** On GitHub, `main` is at `219caca`.
   - **The tag.** `audit/frozen-manifest-7dccbfd` is tag object `1ce51ed…`, which points at commit `7dccbfd`. `7dccbfd` and `0dd9632` are both in `main`.
3. **SR-115 (low, privacy; owner action).**
   - The merge commit's author field carries the agent account's display name and a work e-mail address. Every other commit on the branch uses a no-reply address.
   - The repository is public, so that address is now in `main`'s history. Removing it would mean rewriting `main`, which must not happen (`7dccbfd` must stay), so it remains as a residual.
   - **Remedy:**
     - The owner sets that account's e-mail to private on GitHub and uses its no-reply address, so that later web merges use it.
     - Optionally, the owner also turns on "Block command line pushes that expose my email".
   - **Due:** before the next merge.
4. **README.md.**
   - **Line 3 is right:** S02 is built, security-reviewed and signed off, with synthetic data only.
   - **Line 8, first part, is right:** "Signed off on 2026-12-25 … Next is S03 … not started".
   - **Line 8, "with conditions that were met before S02 was merged (SR-54, SR-63)", says a little too much for SR-63.**
     - The code-owner entry for `/.github/workflows/` reached `main` only with the merge.
     - For the S02 pull request itself, SR-63 was met through the author rule (§32 item 4).
     - Replace the phrase with: "with conditions that were met for the S02 merge (SR-54, SR-63; [`docs/evidence/S02_GATE.md`](docs/evidence/S02_GATE.md) §9, §11)".
5. **FROZEN.toml: I want to see that commit before S03 starts.**
   - The record guard checks that each entry matches committed content. It cannot check that the list is complete.
   - In that commit I will check three things:
     - `S02_GATE.md` is frozen at the commit that holds §13;
     - every file of `s02_gate_hosted_4d62b9b/` has an entry;
     - the prefix of this file is moved to its committed content.

Next finding ID: SR-116.
