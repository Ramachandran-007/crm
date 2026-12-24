# 10 — Agent-made: delivery by coding agents, and provenance of agent output in the product

**Date:** 2026-12-24
**Status:** PROPOSAL - design only, not ratified, not implemented
**Author:** design agent (roadmap fan-out, area "agent made"). No code, test, CI or frozen record was changed. Every script, file and table named "proposed" below does not exist yet.

## 1. Scope

"Agent made" is treated as two linked topics.

- **(A) Delivery model.** This product is built by coding agents under human gates. This file proposes the process that lets agents build S02..S12 quickly without weakening evidence. It rests on blueprint §17 (exit criteria, §17.4 evidence format), §18 (fan-out work model, §18.3 handoff contract, §18.4 master instruction), §19, `AGENTS.md`, kickoff §5 and §7, and the owner rulings in `docs/decisions/S01-ratified.md` §8.4–§8.8.
- **(B) Provenance in the product.** Everything an agent produces or does inside the product (plans, research claims, drafts, actions) is labelled as agent-made, attributable and reviewable. It rests on blueprint §6 (agent run contract §6.2, execution path §6.3), §9.1 (`agent_runs`, `evidence_items`, `audit_log`), §9.3 (event envelope), §10.3–§10.4 (approval and chat shapes), `docs/security/THREAT_MODEL.md` §4.3 (attribution) and `docs/product/UX_CONTRACT.md` §4.

Not covered: the technical design of S02 state and events, security controls, observability and UX beyond what (A) and (B) need (sibling roadmap files own those). No web research was done for this file.

Local labels `AM-L<n>` (lessons) and `AM-R<n>` (risks) are row handles for this file only. They are not question IDs.

## 2. Current state (read in the repository on 2026-12-24)

| Topic | What exists | Where |
|---|---|---|
| Agent policy | 9 rules: owned paths, contract first, synthetic only, no claim without output, reviewer is never implementer, human gate, frozen records | `AGENTS.md` |
| Roles and handoff | 10 roles, worktree protocol, YAML handoff contract, master instruction | blueprint §18.1–§18.4 |
| Work plan pattern | Workstream table with exclusive owned paths and a dependency graph | `docs/evidence/S00_EXECUTION_PLAN.md` |
| Gate record | Runs G1–G6 with commands and real output, criteria tables, BLOCKED table, owner sign-off table (unsigned), appended §8 checksums | `docs/evidence/S01_GATE.md`; logs with `SHA256SUMS` in `docs/evidence/s01_gate_98d0a8a/` |
| Gate as code (S01 only) | `make gate-s01`, `make gate-fi`, `make gate-a07`; result check with completeness floor (`S01_MIN_PASSED = 1286`), 38 required modules, pinned compensating cases, duplicate-ID check | `tests/ci/check_gate_report.py`, `infra/local/gate-s01.sh`, `.github/workflows/ci.yml` (jobs `gate-s01`, `gate-fi`, `a07-gate`) |
| Gate mode | A skip, xfail or BLOCKED is a failure; a named exclusion is EXCLUDED, never passed | `tests/conftest.py`, `tests/revenueos_gate.py`, `tests/gate_exclusions.toml` |
| Independent review | 13 sections (§2 onward appended round by round), findings SR-01…SR-44, reviewer reproduces every run | `docs/evidence/S01_SECURITY_REVIEW.md` |
| Question IDs | One register; IDs never reused; alias tables; next free ID stated at the end of the file (Q-124) | `docs/architecture/ADR_QUESTIONS.md` |
| Code owners | 6 path rules, one handle (the repository owner); advisory until branch protection requires Code Owner review | `.github/CODEOWNERS`; review §13.3 SR-42 |
| Provenance groundwork | Event envelope has `actor_type` (`human`/`agent`/`system`), `actor_id`, `causation_id`; UX rule that only structured server fields create badges and controls | `packages/contracts/src/revenueos_contracts/events.py`; `docs/product/UX_CONTRACT.md` §4 |

Not present (checked with `ls` and `grep`): any CI check for frozen records, question IDs, owned paths or commit roles (`tests/ci/` holds six `check_*.py` files, none for these); a `demo` target in `Makefile`; a D-23 purge job (only a comment in `apps/api/src/revenueos_api/store.py`); ADR files for blueprint ADR-009 and ADR-014 (D-24 scheduled them for S01; `docs/architecture/` has `adr-001`…`adr-008` only); any `agent_runs` or provenance table. `git log` shows one author name on all 29 commits.

## 3. Lessons from S00 and S01

Control status: **CI** = enforced automatically; **Reviewed** = caught only when the reviewer looks; **Manual** = depends on a person or a prose rule.

| # | Failure or near miss (evidence) | Control that caught it or was added | Status now |
|---|---|---|---|
| AM-L1 | Stale PASS claim: the implementer's "14 passed" predated a test edit; the gate failed on the reviewed tree (review §1 SR-01, SR-02) | Reviewer reproduces on the tree; gate scripts print `commit:` | Reviewed. Status lines in design docs are not machine-checked |
| AM-L2 | Vacuous checks: a guard that could never fire (SR-01), a tautology test (SR-21), a history scan that could pass on a shallow clone (SR-23), a reviewer probe that renamed nothing (§12.8) | Reviewer mutation checks; self-tests in each checker | CI for checker self-tests; mutation of ordinary tests is Reviewed |
| AM-L3 | Skips and BLOCKED counted as not-failed (SR-05, SR-06, SR-07, SR-15) | Gate mode fails skips, xfail, collection skips, `-s`; session backstop | CI |
| AM-L4 | A needed exception could have hidden other failures (Q-98 edge 413) | Named exclusion file, exact IDs, exact reason, EXCLUDED never passed | CI |
| AM-L5 | Gate check did not bind to the run: removing the compensating tests still gave OK; the floor sat 25 below the tree (SR-30, SR-35, SR-36, SR-37) | Floor = reviewed count, required modules, pinned cases per test | CI; the constants are hand-edited, so Reviewed. Checksums are reported, not compared (SR-44): Manual |
| AM-L6 | Agents rewrote frozen records; 3 of 154 lines changed more than ID tokens (review §9 SR-24, §10) | Frozen-records rule (`AGENTS.md`, §8.6); restore to frozen bytes (§8.8); reviewer's checker lived in a scratchpad | Manual. No committed check |
| AM-L7 | Question labels collided across registers (S00 review REV-20; review §8.1 SR-20) | One register, IDs never reused (§8.5) | Manual. The register's rule 1 still reads "next free: Q-102" while its last line says Q-124 |
| AM-L8 | Authorship had to be asserted in prose ("which I wrote … QA did not write it", review §12.8); git shows one author for every commit | Disclosure in an appended section | Manual. Reviewer ≠ implementer is stated, not provable |
| AM-L9 | A review statement rested on reading, not on a mechanical check, and was incomplete (review §10.4) | Mechanical diff checker with negative tests | Manual (not committed) |
| AM-L10 | Evidence was not bound to the commit: hosted CI had never run; a PR tests the merge SHA; `main` did not exist (`S01_GATE.md` §5; SR-31) | Owner rulings §8.6, §8.8; append-only hosted-run record | Manual, owner action |
| AM-L11 | Approval by chat is not an attributable signature (`S00_GATE.md` §5) | Note asking the owner to sign in a commit they author | Manual, open |
| AM-L12 | The gate record overstated a control that was not in force (SR-41); the only code owner is the PR author (SR-42) | Reviewer rewording; owner choice pending | Manual |
| AM-L13 | A ruling set landed during a review and superseded the reviewer's fix text (review §7.3) | Re-check table | Manual |
| AM-L14 | Records drifted from runs: wrong counts (SR-34), stale statuses (SR-10, SR-19), mis-tagged markers (SR-26), timing-dependent counts cited as evidence (SR-33) | Appended correction rows | Reviewed |
| AM-L15 | Review evidence stayed in session scratchpads, "not committed" (review §2, §8, §9 method rows) | Summary lines pasted into the review | Manual; the raw logs are not durable |
| AM-L16 | Ruled obligations had no tracker: D-24 ADRs and the D-23 purge job do not appear in `S01_GATE.md` | None found | None |
| AM-L17 | Environment detection is a heuristic (SR-27, SR-32) | Human checklist line "no non-local deployment exists" | Manual by design |

## 4. Gaps and risks, ranked

| # | Gap or risk | Why it matters | Addressed by |
|---|---|---|---|
| AM-R1 | Reviewer independence cannot be proven per commit (AM-L8, AM-L12) | It is the control every other claim leans on (assumption A-14) | §5.4, ticket `evidence-roles`, owner action on a reviewer account |
| AM-R2 | Frozen and append-only records are protected by prose only (AM-L6) | A second rewrite would again cost a review round | §5.7, ticket `records-guard` |
| AM-R3 | The gate checker is S01-specific code; S02 would copy and edit constants (AM-L5) | Each copy is a new place for a floor to drift | §6, ticket `gate-as-code` |
| AM-R4 | Creating `docs/evidence/S02_GATE.md` makes `tests/gate_exclusions.toml` INVALID (`tests/revenueos_gate.py` lines 31–33: any `S<NN>_GATE.md` with NN ≥ 02 is an expiry marker), and no edge proxy exists | The S02 gate cannot be recorded until the edge-413 row is settled | Open question `edge-413-in-s02`; ticket `gate-as-code` |
| AM-R5 | A claim can still be written without output in status reports and living docs (AM-L1, AM-L14, AM-L15) | "No claim without output" is the first rule the owner relies on | §5.6, ticket `evidence-roles` |
| AM-R6 | Question IDs can collide again (AM-L7) | 12 parallel agents is the condition that caused REV-20 | §5.8, ticket `records-guard` |
| AM-R7 | Ruled obligations can be lost between stages (AM-L16) | D-23 says the purge job is "built and tested in S01 or S02" | Obligations ledger, §6.1 |
| AM-R8 | The blueprint has no single record that ties an agent artifact to its run, inputs, policy decision and human review | Without it "agent-made" is a UI label with nothing behind it | §8 |
| AM-R9 | Owner load grows with every stage (six ruling sets in S01) | The human gate fails if the owner cannot keep up | §7 |

## 5. Operating model for S02 onward (A)

### 5.1 Roles and owned paths

Paths marked * are proposed and do not exist. One writer per path at any time.

| Role (blueprint §18.1) | Owned paths | Never |
|---|---|---|
| Orchestrator | `AGENTS.md`, `README.md`, `docs/evidence/SXX_GATE.md` (assemble, append), `docs/decisions/*` (append owner rulings only), `docs/process/**`* (tickets, manifests, ledgers), the "Records" duty for `docs/architecture/ADR_QUESTIONS.md` | Implementing reviewed code; signing a gate |
| Architecture | `docs/architecture/adr-*.md`, `C4.md` | Off-contract structure |
| Domain | `packages/contracts/**`, `docs/contracts/**` | Changing a frozen contract version |
| Backend | `apps/api/**`, `packages/domain/**`* | Writing its own security tests (D-07) |
| Workflow | `apps/workers/**`*, `packages/orchestrator/**`* | Outbound effects outside the gateway |
| Platform/SRE | `packages/persistence/**` (migrations, roles), `infra/local/**`, `.github/**`, `Makefile`, `pyproject.toml`, `uv.lock`, `tools/**`* | Any non-local deployment |
| QA/Red-team | `tests/**`, `docs/evidence/SXX_TEST_PLAN.md` | Trusting implementer descriptions as evidence |
| Security reviewer | `docs/security/SXX_SECURITY_TEST_LIST.md`, `docs/evidence/SXX_SECURITY_REVIEW.md` | Writing implementation or test code |
| Documentation/Learning | `docs/learning/**`* (teach-back packs) | Describing behaviour that was not run |
| Human owner | Signature lines, `main`, tags, branch protection, accounts, secrets | — |

Shared hot files (`Makefile`, `.github/workflows/ci.yml`, `uv.lock`, `tests/conftest.py`, `tests/ci/check_gate_report.py`, `ADR_QUESTIONS.md`) have exactly one owner. Another agent that needs a change puts a `SHARED-FILE REQUEST` (path, exact patch, reason) in its status report; the owner applies it. This is how S01's reviewer conditions were applied (review §12.6 C1–C3, §13.5 C1).

### 5.2 Ticket lifecycle

| State (kickoff §7 value) | Entry condition | Exit artifact |
|---|---|---|
| DRAFT (`NOT_STARTED`) | Orchestrator writes the §18.3 YAML; `owned_paths` checked for overlap against every open ticket | Ticket file under `docs/process/tickets/SXX/`* |
| READY (`NOT_STARTED`) | Preconditions true; the security test rows for the ticket exist (D-07); contract sketch and negative cases written (kickoff §5) | Sketch and negative cases appended to the ticket |
| IN_PROGRESS | Agent works only inside `owned_paths`, on the pinned decision-record revision named in the ticket (AM-L13) | Changes in a worktree; evidence entries (§5.6) |
| REVIEW | Implementer's own checks are green and each has an evidence entry | Kickoff §7 status report citing evidence IDs |
| APPROVED FOR COMMIT (`REVIEW`) | Reviewer reproduced the runs and appended a section with the approved-tree digest (§5.5) | Appended review section |
| COMMITTED (`REVIEW`) | Orchestrator commits to the stage branch with the trailers of §5.4; never to `main` | Commit |
| PASS / FAIL / BLOCKED | Decided only at the stage gate, on the committed SHA, by the gate scripts plus the owner | Row in `SXX_GATE.md` |

A ticket is never PASS on its own. A ruling that lands while a ticket is IN_PROGRESS does not apply to it until the orchestrator re-issues the ticket with the new record revision.

### 5.3 Parallel work without file collisions

1. Overlap is refused at DRAFT: proposed `tests/ci/check_owned_paths.py` loads all open ticket files and fails if two tickets' `owned_paths` globs intersect.
2. One git worktree per ticket (blueprint §18.2 item 3); the stage branch is written only by the orchestrator.
3. At commit, the same check compares the commit's changed files with the `owned_paths` of the ticket named in its `Ticket:` trailer. A file outside them fails CI.
4. Schema-first ordering: contracts and migrations are single tickets that finish before their consumers start (S00 pattern: "Domain → QA").
5. New files go in new paths. Two tickets never add to the same module in one round.

### 5.4 Reviewer is never the implementer: evidence per commit

Today the separation is a sentence in each review header. Git cannot confirm it: every commit has the same author name and the same session trailer. Proposal in two steps.

**Step 1 (S02, no owner effort).** Each agent run gets an opaque run ID from the orchestrator, recorded in an append-only ledger `docs/process/ROLES.jsonl`* (`run_id`, role, ticket, files written, started and ended UTC). Every commit carries:

```text
Ticket: <issue_id>
Implemented-By: <role>/<run_id>          (one line per implementing run)
Tests-By: qa/<run_id>
Reviewed-By: security-reviewer/<run_id>
Review-Record: docs/evidence/SXX_SECURITY_REVIEW.md §<n>
Approved-Tree: sha256:<digest>
```

Proposed `tests/ci/check_commit_roles.py` fails a commit when: a trailer is missing; `Reviewed-By` equals any `Implemented-By` or `Tests-By` run; a reviewer run appears in the ledger as writer of any file outside its two owned paths, in any commit of the stage; a `Tests-By` run is also `Implemented-By` for the code its security tests cover (D-07); the review section named by `Review-Record` does not contain the same `Approved-Tree` digest and the words `APPROVE FOR COMMIT`. This is a consistency check on claims that the orchestrator writes. It catches mistakes and makes a false claim a recorded statement. It is not proof.

**Step 2 (needs the owner).** A separate reviewer account approves the pull request, `main` requires Code Owner review, and `CODEOWNERS` grows to the paths listed in review §13.3 SR-43. Only then is the separation enforced by something agents cannot write. A human security reviewer is still required for H2 (`S00_GATE.md` §4: an AI reviewer does not satisfy H2).

### 5.5 Review before commit

Kept from S01: nothing is committed without an appended review section that ends in APPROVE FOR COMMIT; a test changed in order to pass needs reviewer approval (`S01_TEST_PLAN.md` §10 rule 3); approval to commit is never a stage pass. Changed:

- **One review section per ticket** (S01 reviewed diffs of 94 and 114 entries at once, review §1 and §9 scope rows). Small diffs make mutation checks affordable.
- **Approved-tree digest.** The reviewer records a sha256 over the staged tree (`git ls-files -s`) with the review file itself excluded. CI recomputes it for the commit. "Any change to the tree before that run is a new review" (review §12.8) becomes a check.
- **Order per ticket:** security test list rows → QA writes tests from the contract (they skip in dev mode and fail in gate mode until the code exists, as in S00) → implementer codes → reviewer reproduces and mutates at least one guard per ticket (AM-L2).

### 5.6 Evidence capture: no claim without output

Proposed wrapper `tools/evidence/run.sh`* (`make evidence TICKET=… -- <command>`). For each command it writes one line to `docs/evidence/sXX/<ticket>/MANIFEST.jsonl`*: evidence ID, commit SHA, dirty flag plus diff digest, exact command, start and end UTC, exit code, log path, log sha256, tool versions. Logs are scanned by the existing secret scan before they are committed (the S01 gate logs were checked for token, DSN and traceback strings, `S01_GATE.md` header).

Proposed `tests/ci/check_evidence_refs.py` parses status reports, test-plan run tables, review sections and gate records. It fails when a row whose result is PASS, MET, VERIFIED or CLOSED cites no evidence ID; when the cited entry has a non-zero exit code; when the entry's commit differs from the record's commit under test; or when the log's sha256 no longer matches. The reviewer uses the same wrapper, so review evidence stops living in scratchpads (AM-L15). Numbers in records (passed counts, audit lines) are copied by a generator from the JUnit and the log, not typed (AM-L14).

### 5.7 Frozen and append-only records, protected mechanically

Proposed manifest `docs/process/FROZEN.toml`*, itself append-only, one entry per record:

| Mode | Stored | Check (`tests/ci/check_frozen_records.py`*) |
|---|---|---|
| `frozen` | path, since-commit, sha256 of the whole file | File bytes equal the hash. A missing or renamed file fails |
| `append-only` | path, since-commit, line count N, sha256 of the first N lines | The first N lines still hash to the stored value; `git diff --numstat <base>` shows 0 removed lines. A newer entry may raise N; it may never lower it |
| `append-then-freeze` | as append-only, plus the event that freezes it (owner signature commit) | Becomes `frozen` in the commit that carries the signature |

Initial entries, from the owner's definition in S01-ratified §8.6 and the classification in review §10.1: frozen — S00 deliverables, `S00_GATE.md`, `S00_REVIEW.md`, `S00_EXECUTION_PLAN.md`, `docs/evidence/s01_gate_98d0a8a/**`; append-only — `S01-ratified.md`, `S01_SECURITY_REVIEW.md`; append-then-freeze — `S01_GATE.md` and `S01_TEST_PLAN.md` (§8.8). Two additions need the owner's confirmation because §8.6 does not name them: `docs/specs/**` as frozen, and the existing rows of `ADR_QUESTIONS.md` as append-only (review §10.1 classes that file as not frozen, but its own rule 2 and its 2026-12-12 section leave earlier rows as written). The manifest pins the bytes as they stand at adoption, including the six files whose token-only edits were acknowledged (review §13.1). Negative self-tests: one token changed in a frozen file; a line inserted mid-file; a manifest entry deleted or its N lowered; a frozen file renamed. Each must fail and name the path.

### 5.8 Question IDs

1. An agent never writes a question label. It writes a request in its status report: `slug`, question text, restrictive default applied, proposed decider. Until an ID exists it cites the slug, for example `[q:relay-db-role]`.
2. The Records duty (one run at a time) appends a dated section to `ADR_QUESTIONS.md` with the next free IDs and a slug → ID table, in a commit that touches no other file.
3. Proposed `tests/ci/check_question_ids.py` fails when: a `Q-<n>` cited outside frozen files and `docs/specs/` is not in the register; an ID is defined twice; the highest ID is lower than at the base commit; the "next free" note is not highest + 1; an added line in a non-frozen file uses a retired label family (`ADR-Q<n>`, `SRQ-<n>`, `BE-Q<n>`, `QA-Q<n>`, bare `Q<n>`).
4. Finding, decision, assumption and test labels stay out of the register (its rule 4). Each family needs one assigning document; for S02 that is the stage's review file for `SR-` and `S01-ratified.md` successors for rulings.

## 6. Gate as code (A)

### 6.1 What scripts and CI check

| Gate condition | Check | Exists? |
|---|---|---|
| Suite result is clean, complete and bound to the run | `check_gate_report.py`, generalised to read a stage file `tests/gates/SXX.toml`* (ignored dirs, required modules, reviewed passed count, pinned cases). S01 constants stay as they are | S01 only |
| Each blueprint §16.2 exit criterion is demonstrated | The stage file maps every criterion to exact test node IDs and a pinned case count; each must be present and PASSED in the gate JUnit (the technique of `S01_COMPENSATING_CASES`) | Proposed |
| Each assumption due at this stage is verified e2e (S01-ratified §5.1 rule 2) | Same mapping, per assumption ID | Proposed |
| Exceptions are named, ruled and unexpired | `tests/gate_exclusions.toml` rules, per stage | Yes (S01) |
| Commit under test is clean and is the reviewed commit | Gate record's SHA = evidence manifest SHA = PR head SHA of the hosted run; artifact checksums compared, not only printed (closes SR-44) | Proposed `check_gate_record.py`* |
| Review is complete | Findings ledger `docs/evidence/sXX/findings.jsonl`* (append-only): no finding open that blocks the gate; every other open finding has severity, owner and due stage (blueprint §17.4) | Proposed |
| No claim without output | `check_evidence_refs.py`* on the gate record | Proposed |
| Records intact; IDs valid; paths owned; roles separated | §5.7, §5.8, §5.3, §5.4 checks | Proposed |
| Obligations carried forward | `docs/process/OBLIGATIONS.toml`*: one entry per ruled obligation (source ruling, due stage, closing evidence ID). The gate fails if an entry due at this stage is open | Proposed |
| Existing static rows | `check_no_outbound.py`, `check_migrations.py`, `check_dsn_hygiene.py`, `check_probe_roles.py`, `check_tenant_context.py`, scans | Yes |
| No stage advance without signature | Fails if a commit carries a ticket of stage N+1 while `S<N>_GATE.md` has no owner decision line whose `git blame` author is in the owner allowlist | Proposed. An accident guard until commits are signed |

`make gate-sXX` runs the stage's runs; `make gate-record-check STAGE=SXX`* runs every row above against the gate record. The owner is asked to look only after it exits 0.

### 6.2 What stays human

| Item | Why a script cannot do it |
|---|---|
| Live demo on a fresh clone, run by the owner (blueprint §18.2 item 6, H3) | The point is that a person outside the agent session reproduces it |
| Teach-back (blueprint §19.5; §17.1 last bullet) | It measures the owner's understanding. The script checks only that the section is non-empty and owner-authored |
| Rulings: exclusions, accepted risks and their expiry, scope changes | Authority, not computation |
| "No non-local deployment exists" and similar attestations (SR-27) | Facts outside the repository |
| Whether a test means what its name says | Reviewer judgement plus mutation checks |
| Legal, consent, spend and real-data decisions (H2, H4, H5, H7, H8) | Named accountable people (blueprint §16.5) |
| The signature | Blueprint §16.5: attributable identity, date, version, evidence links, objections |

### 6.3 Reusable stage-gate template

Derived from `S01_GATE.md` §1–§8 and blueprint §17.4. Sections 1–6 are generated from the manifest and JUnit; section 7 is typed only by the owner; later sections are appended.

```markdown
# SXX Gate — Evidence and Sign-off
**Status:** EVIDENCE RECORDED — AWAITING HUMAN SIGN-OFF. SXX is NOT passed until the owner signs §7.
| Field | Value |
|---|---|
| Commit under test / container digests | <40-hex SHA>, branch, working tree clean (0 entries) |
| Date (UTC), run by, reviewer | <who ran; who reproduced; neither implemented the reviewed code> |
| Environment, synthetic dataset version | <stack, image digests, seed version; no production, paid or customer resource> |
| Binding rules, ADRs reviewed | <decision-record sections; ADR list> |
| Stage file, exclusion file, checksums | tests/gates/SXX.toml sha256; exclusions sha256; compensating files sha256 |
| Evidence bundle | docs/evidence/sXX/ (MANIFEST.jsonl, SHA256SUMS) |
## 1. Runs on <SHA>            | # | Command | Exit and real summary line | Evidence ID |
## 2. Exit criteria (blueprint §16.2 row, kickoff)   | Criterion | Test node IDs | Evidence ID | PASS / FAIL / BLOCKED |
## 3. Assumptions and added conditions due at SXX    | ID | Required layer | Evidence ID | Result |
## 4. Blueprint §17.4 items not covered above
- Failure-injection reproduction steps:
- Cross-tenant, authorization and data-retention proof:
- Agent evaluation metrics / confidence intervals (S04 onward; "not applicable" before):
- Cost and performance measurements:
## 5. BLOCKED and EXCLUDED     | Item | Why | Alternative evidence | Ruling or owner decision needed |
## 6. Open findings and obligations   | ID | Severity | Owner | Due stage |   (from findings.jsonl, OBLIGATIONS.toml)
## 7. Human sign-off (owner only; typed and committed by the owner)
| Item | Decision |
|---|---|
| Hosted CI run on this SHA green (URL) | ☐ |
| Each owner decision listed in §5 and §6 | |
| Attestations (no non-local deployment; secrets rotated; …) | ☐ |
| Demo run by me on a fresh clone | ☐ |
| Teach-back summary, in my words | |
| Independent reviewer decision | PASS / FAIL / BLOCKED |
| **SXX gate** | ☐ APPROVE ☐ APPROVE WITH CHANGES ☐ REJECT |
| Name, date, version, objections | |
## 8+. Appended sections (dated; hosted-run record with head SHA, merge SHA, per-job results, compared checksums)
```

## 7. What the owner personally does, and how to keep it small

Every stage: answer one ruling table, open or update the pull request so hosted CI runs, run the demo on a fresh clone, do the teach-back, sign §7 in a commit they author.

| Stage | Extra owner actions (blueprint gate) |
|---|---|
| S01 (pending) | As listed in `S01_GATE.md` §7 and S01-ratified §8.6, §8.8: protect `main`, tag the baseline commit, draft PR, rotate local `.env`, demo, teach-back, sign |
| S02 | Rule on the edge-413 row (AM-R4); choose the reviewer-account option (SR-42); confirm hosted CI for every stage |
| S03 | None beyond the standard five (Temporal hosting stays open until S10, Q-112) |
| S04 | Model provider and its terms (Q-111, assumption A-10); authorise any paid model spend; blind-label samples (H4) |
| S05 | Approve the data-source review; label part of the 200-profile set with a domain reviewer (H4) |
| S06 | Decide the open UX questions Q-114…Q-123; test on real devices (blueprint §17.2 Frontend) |
| S07 | Written contact policy; name the second approver (D-17); legal review before any channel (D-16); H5 preparation |
| S08 | Run the §16.4 vertical-slice demo |
| S09 | Engage independent human security testing (H2, H6); legal retention values (D-23); hosting region (D-18) |
| S10 | Authorise cloud accounts and spend; witness restore and rollback drills (H6) |
| S11 | Customer contract, campaign and sender approvals (H5, H7); stop drill |
| S12 | Named signatories for go/no-go (H8) |

Keeping the load small without removing the gate:

1. **One ruling table per round.** Each row arrives with the restrictive default already applied, so silence never blocks safe work; the owner writes only "accept" or the change. No agent interrupts the owner mid-ticket except on a stop condition of blueprint §18.4.
2. **Preflight first.** `make gate-record-check` must exit 0 before the owner is asked to read a gate record.
3. **One-command demo** that prints expected next to actual for each exit criterion, with the SQL rows to inspect.
4. **Teach-back pack** from the Documentation agent: five questions for the stage, with file and line pointers. The answers are the owner's own words.
5. **Owner-only platform actions batched once** (branch protection, required check names, reviewer account, tags) with exact commands, as review §13.5 did for check names.
6. **Signature is one small commit** that changes only §7 lines; the frozen-record check then freezes the file.

## 8. Provenance contract for agent output inside the product (B)

### 8.1 Principles

1. Provenance is written by deterministic orchestrator code from the trusted run context (blueprint §6.2: "The orchestrator creates trusted context from authenticated state"). A model never supplies a provenance field; typed model output forbids extra keys. There is no model-to-SQL path.
2. No artifact without provenance: the artifact row and its provenance row are written in one transaction, like goal and outbox in S01.
3. `origin` is derived from the authenticated principal type, never from text or from the client.
4. Timestamps come from the database clock in the writing transaction (precedent: S01-ratified §8.5, SR-17 row, "database time, never the caller's clock").
5. Provenance records are append-only. A human edit creates a new revision; nothing is overwritten.

### 8.2 Record `revenueos.provenance.v1` (proposed; the blueprint has no such record)

| Field | Content | Required when |
|---|---|---|
| `provenance_id`, `tenant_id` | Server-generated ID; tenant from the principal, under FORCE RLS | Always |
| `artifact_type`, `artifact_id`, `artifact_version`, `content_hash` | `plan`, `task`, `claim`, `qualification`, `draft`, `action_intent`, `chat_message`, `proposal`, `kpi_report`; sha256 of the canonical (RFC 8785, D-08) content | Always |
| `origin` | `agent`, `human`, `system`, `external` (inbound customer or source text), `mixed` (agent text later edited by a human) | Always |
| `agent_run_id`, `agent_type`, `agent_version` | Blueprint §6.2 run identity | `origin` is `agent` or `mixed` |
| `model_policy_id`, `prompt_release_id`, `tool_manifest_version` | Model and configuration by reference (blueprint §6.2; §9.1 `agent_runs` "model, prompt, tool manifest"). Raw prompts are not stored by default (`PRIVACY_DATA_MAP.md` `agent_runs` row). §6.2 has no prompt field: `prompt_release_id` is an addition | `origin` is `agent` or `mixed` |
| `adapter_kind`, `simulated` | `mock` or `real`; `simulated=true` for mock and sandbox output (D-15 item 7) | `origin` is `agent` or `mixed` |
| `goal_id`, `task_id`, `input_evidence_ids[]`, `input_artifact_refs[]` | What the run was given; evidence IDs must resolve inside the tenant | Agent output; empty list allowed only where the artifact type permits it |
| `on_behalf_of_principal_id` | The human whose goal the agent serves (`THREAT_MODEL.md` §4.3 "Attribution") | Agent output |
| `policy_decision` | `decision_id`, outcome (`allow`, `deny`, `needs_approval`, `not_applicable`), `policy_version`, `risk_tier` | Always; never `not_applicable` for `action_intent` |
| `human_review[]` | Approver's human identity (D-17), role, decision, `approval_id`, step-up flag, database time | When a human approved or rejected |
| `revisions[]` | Per human edit: editor identity, base and new `content_hash`, database time | When edited |
| `created_at`, `trace_id`, `usage_ledger_ref` | Database time; correlation; cost by reference, integer paise | Always (`usage_ledger_ref` once metering exists) |

**Storage.** Proposed tenant-scoped table `artifact_provenance` plus `artifact_revisions`, next to blueprint §9.1 `agent_runs`, `evidence_items` and `approval_decisions`. The app role gets INSERT and SELECT only; no UPDATE or DELETE grant (the S01 grant pattern). Every artifact table carries a NOT NULL reference to its provenance row, checked at commit. Each write also emits an outbox event whose envelope already carries `actor_type`, `actor_id` and `causation_id` (blueprint §9.3; field names are fixed by D-02, so `on_behalf_of` and `provenance_id` travel in the payload, not as new envelope fields).

**To the user interface.** The chat envelope (blueprint §10.4) gains one additive server-authored object, `provenance`: `provenance_id`, `origin`, `agent_type`, `agent_version`, `simulated`, `human_edited`, `review_count`. The client renders a fixed label from these fields only ("Agent draft · simulated", "Agent draft, edited by a person", "Written by a person"), consistent with `UX_CONTRACT.md` §4 rule 2 (model prose can never create badges). The detail sheet (UX region R6) reads the full redacted record from a proposed `GET /v1/provenance/{id}`. Approval cards show the label and the content hash they bind to.

### 8.3 Negative cases (each becomes a security test row)

| # | Case | Required result |
|---|---|---|
| 1 | Artifact insert with no provenance row | Transaction fails; no artifact is stored |
| 2 | Approval requested for an artifact whose provenance is incomplete (agent origin with no run, unknown `model_policy_id`, unresolved evidence ID) | Approval is not created; policy decision `deny` with reason `provenance_incomplete` |
| 3 | Dispatch of an action whose provenance or approval binding fails the pre-dispatch re-check (blueprint §9.4 "current policy rechecked") | Not sent; action goes to `blocked` |
| 4 | Human edits an approved draft | New revision, `origin=mixed`, new `content_hash`; the earlier approval is invalid (blueprint §10.3) |
| 5 | Client or model sends `origin`, `agent_version`, `generated_at` or any provenance field | 422 for the client; typed-output rejection for the model; nothing stored |
| 6 | Model text claims "approved by the owner" or imitates a label | Rendered as plain text; label still comes from structured fields |
| 7 | `input_evidence_ids` contains another tenant's ID | Treated as not found; the run fails closed; no artifact |
| 8 | UPDATE or DELETE on a provenance row by the app role | Permission denied; catalog test proves the grants |
| 9 | Same run output delivered twice (at-least-once) | One artifact and one provenance row (unique on tenant, run, artifact type, output index) |
| 10 | Mock-adapter output counted as a verified outcome | Refused; metric stays labelled simulated (D-15 item 7) |
| 11 | Claim with zero evidence used as the deciding reason for qualification | Refused by the rubric check; UI shows "No source attached" (UX contract §5.2) |
| 12 | Run started with an agent version, prompt release or tool manifest that is not a registered release (blueprint ADR-012) | Run refused before any model call |
| 13 | Agent principal attempts `approval.decide` or writes a `human_review` entry | Denied (threat model §4.3 "No approval by agents") |
| 14 | Requester approves their own R3 action | Denied; identities compared by human identity (D-17) |

Limit to state plainly: provenance records who submitted content and through which path. A person who pastes agent-written text into a human edit is recorded as the human editor.

## 9. Plan by stage

| Stage | (A) process and gate | (B) provenance | Negative cases the gate must show | Depends on |
|---|---|---|---|---|
| S02 | Records guard, evidence wrapper, role trailers, stage file `S02.toml`, gate template first used; obligations ledger seeded (D-23 purge job, D-24 ADRs) | Every state transition and audit event carries `actor_type`, `actor_id`, `causation_id`; draft `ProvenanceV1` contract (no table yet) | Frozen-file edit fails CI; missing trailer fails; exit criterion without a passing node fails; agent actor cannot cancel a `paused_budget` goal (S01-ratified §8.5) | S01 signature; sibling S02 design |
| S03 | Stage file for worker-kill tests; deterministic-replay evidence entries | Workflow and activity IDs join the run context | Worker killed mid-operation: no lost goal, no repeated effect | S02 |
| S04 | Eval report becomes a gate input (blueprint §17.4 metrics row); release registry check | `agent_runs` and `artifact_provenance` tables; plan and task provenance | §8.3 cases 1, 5, 9, 12 | Model gateway, spend caps (sibling files) |
| S05 | Labelled-set version pinned in the gate header | Claim and qualification provenance with evidence | §8.3 cases 7, 11 | Evidence store |
| S06 | Device matrix rows as human-attested evidence entries | Labels and detail sheet in the PWA | §8.3 case 6; forged-card row DEV-FORGEDCARD of the UX contract | UX file |
| S07 | Gate requires the written contact policy as an obligation entry; step 2 of §5.4 in force before this stage (proposed default) | Draft, action intent and approval binding | §8.3 cases 2, 3, 4, 13, 14 | Policy gateway |
| S08 | §16.4 demo script as the one-command demo | `external` origin for replies and webhook content | Inbound text cannot change origin or approvals | Webhooks |
| S09 | Human security review evidence enters the gate record (H2, H6) | Provenance in the audit export; privacy-request handling of provenance | Cross-tenant provenance read returns not found | Identity, privacy |
| S10–S12 | Gate records add restore, rollback, pilot and release sign-offs (H6–H8); each needs owner authorization | Provenance shown in pilot and audit evidence | Stop drill leaves provenance intact | SRE, legal |

## 10. First tickets (S02; start only after the S01 gate is signed)

Ticket IDs are slugs on purpose. The orchestrator assigns numbers once, across all roadmap files, to avoid a repeat of the label collisions in AM-L7. This area was allowed eight tickets: three process tickets and the five-ticket S02 product breakdown.

```yaml
- issue_id: ROS-S02-records-guard
  objective: "Protect frozen and append-only records and the question-ID register by CI checks"
  preconditions: ["S01_GATE.md §7 signed", "owner confirms the initial frozen list (review §10.1)"]
  owned_paths: ["docs/process/FROZEN.toml", "docs/process/OBLIGATIONS.toml", "tests/ci/check_frozen_records.py", "tests/ci/check_question_ids.py", "tests/ci/test_records_guard.py"]
  interfaces_to_preserve: ["bytes of every frozen record", "ADR_QUESTIONS.md rules 1-5", "existing tests/ci checks"]
  constraints: ["no frozen record edited", "no new question ID minted", "no CI wiring in this ticket"]
  negative_tests: ["token changed in frozen file", "line inserted mid append-only file", "manifest entry deleted or N lowered", "frozen file renamed", "unregistered Q-ID cited", "ID defined twice", "next-free note wrong", "retired label family in an added line"]
  evidence_required: ["checker self-test output", "run on the real tree at the S01-signed commit: exit 0", "commit SHA"]
  done_when: "security reviewer reproduces each negative test failing and the clean tree passing"

- issue_id: ROS-S02-evidence-roles
  objective: "Evidence wrapper and manifest; commit role trailers, role ledger and owned-path checks"
  preconditions: ["S01_GATE.md §7 signed"]
  owned_paths: ["tools/evidence/**", "docs/process/ROLES.jsonl", "tests/ci/check_evidence_refs.py", "tests/ci/check_commit_roles.py", "tests/ci/check_owned_paths.py", "tests/ci/test_evidence_roles.py"]
  interfaces_to_preserve: ["kickoff §7 status report format", "existing Makefile targets"]
  constraints: ["logs pass the secret scan before commit", "no network", "wrapper never edits the command's output"]
  negative_tests: ["PASS row with no evidence ID", "evidence entry with non-zero exit", "entry commit differs from commit under test", "log altered after capture", "missing trailer", "reviewer run equals implementer run", "changed file outside the ticket's owned_paths", "two open tickets with overlapping globs"]
  evidence_required: ["self-test output", "one real ticket carried end to end through the wrapper", "commit SHA"]
  done_when: "security reviewer approves; the limits of trailers (claims, not proof) are stated in the tool's README"

- issue_id: ROS-S02-gate-as-code
  objective: "Stage-configured gate: tests/gates/S02.toml, exit-criteria binding, gate-record check, CI wiring of all new checks, edge-413 row settled"
  preconditions: ["ROS-S02-records-guard and ROS-S02-evidence-roles approved for commit", "owner ruling on edge-413-in-s02"]
  owned_paths: ["tests/gates/**", "tests/ci/check_gate_record.py", "tests/ci/check_gate_report.py", "tests/ci/test_gate_report.py", "infra/local/gate-s02.sh", ".github/workflows/ci.yml", ".github/CODEOWNERS", "Makefile"]
  interfaces_to_preserve: ["make gate-s01 result on the S01 commit: 1286 passed, 3 excluded", "S01 constants and self-tests", "exclusion rules of tests/revenueos_gate.py"]
  constraints: ["a floor equals the reviewed count, no margin", "no exclusion without an owner ruling", "workflow keeps contents: read and SHA-pinned actions"]
  negative_tests: ["exit criterion mapped to a missing node", "mapped node skipped or failed", "parametrisation removed with count padded", "gate record SHA differs from hosted head SHA", "artifact checksum differs from record", "obligation due at S02 still open", "stage N+1 ticket commit while S02 gate unsigned"]
  evidence_required: ["make gate-s01 unchanged result", "tampered-artifact probe table (as review §12.3 R4)", "hosted CI run URL", "commit SHA"]
  done_when: "reviewer reproduces probes; owner sees make gate-record-check exit 0 on a rehearsal record"

- issue_id: ROS-S02-security-test-list
  objective: "Security reviewer writes the S02 security test list before implementation (D-07)"
  preconditions: ["S01_GATE.md §7 signed", "contracts sketch from ROS-S02-contracts available"]
  owned_paths: ["docs/security/S02_SECURITY_TEST_LIST.md"]
  interfaces_to_preserve: ["S01 security rows still required", "row ID family assigned in this file only"]
  constraints: ["every row cites a ratified decision or an open question by ID", "example-* placeholders only"]
  negative_tests: ["relay reads another tenant's event outside its role scope", "invalid transition", "stale row_version", "agent actor attempts cancel", "duplicate delivery under concurrency", "UPDATE path exercises RLS WITH CHECK (Q-73 condition)", "purge role cannot touch other tables (Q-67)"]
  evidence_required: ["list with status column", "mapping to blueprint S02 exit gate"]
  done_when: "orchestrator confirms every S02 exit criterion has at least one row; QA accepts the rows as implementable"

- issue_id: ROS-S02-contracts
  objective: "Contracts minor version: typed goal transitions, pause/cancel commands, S02 event types, consumer model, actor attribution rules, draft ProvenanceV1"
  preconditions: ["S01_GATE.md §7 signed", "rulings on Q-51 and Q-52 or their restrictive defaults"]
  owned_paths: ["packages/contracts/**", "docs/contracts/**"]
  interfaces_to_preserve: ["POST /v1/goals", "GET /v1/goals/{id}", "revenueos.event.v1 field names (D-02)", "ErrorV1 code set", "number rule"]
  constraints: ["additive only; backward-compatibility test", "no client-supplied actor or origin field", "money integer paise"]
  negative_tests: ["transition not in the table", "completed without success predicate", "unknown event version rejected by consumer", "extra provenance key in typed output rejected", "agent actor on a human-only transition"]
  evidence_required: ["contract test output", "exported JSON Schemas", "diff of STATE_MACHINES.md", "commit SHA"]
  done_when: "security reviewer approves; QA contract tests pass against the package"

- issue_id: ROS-S02-state-machine
  objective: "Migration (transition columns, inbox and audit tables, relay and purge role grants) and API for versioned transitions, pause and cancel, each with an outbox event in the same transaction"
  preconditions: ["ROS-S02-contracts committed", "ROS-S02-security-test-list issued", "A-07 gate still green"]
  owned_paths: ["packages/persistence/**", "apps/api/**", "infra/local/db/**"]
  interfaces_to_preserve: ["S01 endpoints and error precedence (Q-71)", "RLS on every tenant table", "three role-named DSNs", "assert_profile_safety order"]
  constraints: ["UPDATE WHERE status = expected AND row_version = v; zero rows is a conflict, never a retry loop", "previous state persisted, not inferred", "no BYPASSRLS in migrations"]
  negative_tests: ["concurrent pause and cancel", "transition with stale version", "cross-tenant transition returns 404", "forced fault after transition insert rolls back both rows", "suspended tenant cannot transition"]
  evidence_required: ["make gate-a07 and make gate-s01 output", "migration up/down evidence", "SQL rows before and after", "commit SHA"]
  done_when: "reviewer approves for commit; rows pass in the S02 gate run on the committed SHA"

- issue_id: ROS-S02-relay-dedupe-audit
  objective: "Outbox relay process with its own DB role, consumer inbox dedupe, event audit, D-23 idempotency purge job"
  preconditions: ["ROS-S02-state-machine migration approved for commit", "rulings on Q-11, Q-74, Q-67 or their restrictive defaults"]
  owned_paths: ["apps/workers/**", "packages/orchestrator/**"]
  interfaces_to_preserve: ["outbox column to envelope map (D-02)", "app role grants unchanged", "no outbound network (check_no_outbound)"]
  constraints: ["at-least-once delivery with business idempotency", "relay role limited to outbox columns it needs", "no Temporal (S03)"]
  negative_tests: ["relay killed after publish before mark: no lost and no duplicate business effect", "two consumers same event", "reordered events", "relay role reads goals table: denied", "purge deletes only rows older than 7 days"]
  evidence_required: ["failure-injection output on the throwaway stack", "connection-role audit", "commit SHA"]
  done_when: "reviewer approves for commit; FI rows pass in the S02 gate run"

- issue_id: ROS-S02-qa-gate
  objective: "QA suites for S02, the S02 test plan, the gate run and the gate record from the template"
  preconditions: ["ROS-S02-contracts committed", "ROS-S02-gate-as-code committed"]
  owned_paths: ["tests/acceptance/**", "tests/security/**", "tests/failure_injection/**", "tests/contract/**", "docs/evidence/S02_TEST_PLAN.md"]
  interfaces_to_preserve: ["gate mode rules (skip, xfail, BLOCKED fail)", "S01 rows keep passing", "QA imports no implementation internals"]
  constraints: ["tests written from contracts before implementation", "a test changed to pass needs reviewer approval"]
  negative_tests: ["all rows of the S02 security test list", "blueprint exit gate: outbox crash recovery, invalid transition denied, dedupe under concurrency"]
  evidence_required: ["make gate-s02 output via the evidence wrapper", "JUnit and logs with SHA256SUMS", "hosted CI URL"]
  done_when: "make gate-record-check exits 0 and the owner signs S02_GATE.md §7"
```

**Order.** `records-guard`, `evidence-roles`, `contracts` and `security-test-list` start in parallel (disjoint paths; the test list needs the contracts sketch, not the commit). `gate-as-code` follows the first two and is the only ticket that edits `ci.yml` and `Makefile`. `state-machine` follows `contracts` and the test list. `relay-dedupe-audit` follows the `state-machine` migration and runs in parallel with its API part. `qa-gate` writes tests in parallel with both implementation tickets and closes the stage.

```mermaid
flowchart LR
  S01[S01 gate signed] --> RG[records-guard] & ER[evidence-roles] & C[contracts] & TL[security-test-list]
  RG & ER --> GC[gate-as-code]
  C --> TL
  C & TL --> SM[state-machine] --> RD[relay-dedupe-audit]
  C & GC --> QA[qa-gate]
  SM & RD --> QA --> G{{Owner signs S02_GATE §7}}
```

## 11. Proposed changes to `AGENTS.md` (text only; `AGENTS.md` is not edited by this file)

```markdown
- Every commit names its ticket and roles in trailers (Ticket, Implemented-By, Tests-By, Reviewed-By,
  Review-Record, Approved-Tree). A commit without them, or whose reviewer run also implemented, fails CI.
- A result word (PASS, MET, VERIFIED, CLOSED) in any report or record must cite an evidence ID produced by
  the evidence wrapper on the commit under test. Numbers in records are generated, not typed.
- Frozen and append-only records are listed in docs/process/FROZEN.toml and enforced by CI. To correct a
  frozen record, append a dated section; never edit in place, even to fix an obvious error.
- Agents never mint a label. Request a question by slug in the status report; cite the slug until the
  Records duty assigns the ID in docs/architecture/ADR_QUESTIONS.md.
- A shared file has one owner. Ask for a change with a SHARED-FILE REQUEST; do not edit it.
- A ruling applies to a ticket only after the orchestrator re-issues the ticket with the new record revision.
- A gate record is presented to the owner only after `make gate-record-check` exits 0. Section 7 of a gate
  record is written by the owner alone, in a commit the owner authors.
- A ruled obligation is entered in docs/process/OBLIGATIONS.toml with its due stage when the ruling is recorded.
```

## 12. Needs owner authorization

| Item | Why it is not authorized today | Covering gate |
|---|---|---|
| Hosted CI runs for S02 onward (Actions minutes) | S01 was ruled case by case (S01-ratified §8.6) | Owner ruling per stage or standing |
| Reviewer account, branch protection, required checks, signed commits | Owner-only platform actions (SR-42, §8.8) | H1/H2 |
| Merging any stage branch to `main` | `AGENTS.md` | Each stage gate |
| Paid model spend and a real model provider (S04) | `AGENTS.md`; Q-111 open | H4, G3 |
| Real data sources or customer data (S05 onward) | D-13: none until G5 | G3 (approved dataset), G5 |
| Human independent security review, penetration test | Outside agents' authority | H2, H6 |
| Any real message, call or campaign | `AGENTS.md`; D-16 | H5, G5 |
| Cloud provisioning (S10) | `AGENTS.md` | H6, G5/G6 |
| Live pilot and production release | `AGENTS.md` | H7, H8; G5, G6 |

## 13. Open questions for the owner

| Slug | Question | Recommended default |
|---|---|---|
| `edge-413-in-s02` | The S01 exclusion becomes invalid when `S02_GATE.md` exists (AM-R4). Build a loopback edge proxy in S02 so the three rows run, or rule a new named exclusion? | Let it expire as coded; SRE builds a local edge in S02. A new exclusion only by explicit ruling with a compensating control |
| `reviewer-identity` | When does a separate reviewer account exist (SR-42)? | Trailers and ledger from S02; separate account before any stage that adds an external effect (S07) and a human reviewer before G5 |
| `owner-signature` | What counts as the owner's signature (`S00_GATE.md` §5 note)? | A commit authored by the owner that changes only §7 lines; signed commits once configured |
| `hosted-ci-each-stage` | Is a hosted CI run on the gate commit required at every stage? | Yes, same rule as S01-ratified §8.6 |
| `frozen-list` | Is the initial frozen and append-only list of §5.7 correct, including the two additions (`docs/specs/**`, existing `ADR_QUESTIONS.md` rows)? | Yes as listed; new stage test plans are append-only from their first commit |
| `ticket-location` | Where do handoff contracts and process manifests live? | `docs/process/` (new; outside frozen directories) |
| `ticket-ids` | Who numbers tickets across roadmap files? | The orchestrator, once, before S02 starts |
| `s01-obligations` | D-24 scheduled blueprint ADR-009 and ADR-014 for S01 and no file was found; the ROS-009 demo target is not in `Makefile` | Treat both as open items at the S01 signature; carry the ADRs into the obligations ledger with due stage S02 if the owner accepts |
| `review-batch-size` | One review section per ticket (slower per round, smaller diffs)? | Yes |
| `provenance-storage` | Adopt `artifact_provenance` as a new table, or extend `agent_runs` and `audit_log` only? | New table; decide with the S04 design |
| `prompt-retention` | Are raw prompts ever stored with provenance? | No; references and hashes only (privacy data map default) |
| `provenance-on-erasure` | What remains of provenance after a privacy erasure (WF-12)? The blueprint is silent | Keep IDs, hashes and decisions; remove content; decide with legal before G5 |
| `ai-disclosure-outbound` | Must outbound messages tell recipients they were drafted by an agent? The blueprint is silent | Undecided; sandbox only; legal decides before H5 |

## 14. Sources

Repository paths read (no external sources; no web research):
`AGENTS.md`; `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` §5, §6, §9.1, §9.3–§9.6, §10.3–§10.5, §15, §16, §17, §18, §19; `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`; `docs/evidence/S00_EXECUTION_PLAN.md`, `S00_GATE.md`, `S00_REVIEW.md` (§1, findings table), `S01_GATE.md`, `S01_SECURITY_REVIEW.md` (§1–§13), `S01_TEST_PLAN.md` (§10 and section list), `s01_gate_98d0a8a/` (file list); `docs/decisions/S01-ratified.md`; `docs/architecture/ADR_QUESTIONS.md` (rules, registers, final "next free" note); `docs/contracts/STATE_MACHINES.md` (rules for implementers); `docs/security/THREAT_MODEL.md` §4.3, `PRIVACY_DATA_MAP.md` (rows for `agent_runs`, `evidence_items`); `docs/product/UX_CONTRACT.md` §2–§5; `tests/ci/check_gate_report.py`, `tests/ci/` (file list), `tests/gate_exclusions.toml`, `tests/revenueos_gate.py` (expiry markers); `.github/CODEOWNERS`, `.github/workflows/ci.yml` (job list); `Makefile` (target list); `infra/local/gate-s01.sh` (header); `git log` (authors, messages).

Unverified or assumed: that sibling roadmap files propose a compatible S02 technical design; that GitHub behaves as review §13.3–§13.5 describes (taken from the review, not re-checked); effort and duration of any ticket (no estimate is given).
