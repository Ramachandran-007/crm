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
