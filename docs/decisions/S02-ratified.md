# S02 Ratified Decision Record (D-26 … D-42)

- **Source:** owner, 2026-12-25, via session chat. The orchestrator listed the decisions that block the start of S02 (`docs/roadmap/README.md` §5, rows marked "Blocks S02 start: Yes", on branch `claude/roadmap-s02-plus` at `ed6cbd1`), summarised the main ones in plain words, linked the full list and asked whether to use the recommended choice for all of them. The owner answered: "Use recommended choices".
- **Status:** D-26 … D-42 **RATIFIED**. Each can be changed later by the owner in an appended, dated section.
- **Binding for:** every agent working on S02. `docs/decisions/S01-ratified.md` (D-01 … D-25 and its §8) stays in force; this record adds to it.
- **Growth rule:** append-only (S01-ratified §8.6). Nothing below is edited after it is committed.

The first of the 18 rows was not a choice: the S01 gate had to be signed. The owner signed it in `212312c` (`docs/evidence/S01_GATE.md` §11, decision "Approved", with conditions) and merged pull request 1 into `main` as `4b242b7`.

## 1. Rulings

| ID | Question | Ratified rule |
|---|---|---|
| **D-26** Relay database access | Q-11, Q-74 | One dedicated relay role with SELECT and limited UPDATE on `outbox_events` only, through one documented and audited row-level-security policy (the registered default of Q-11). No other role gets a cross-tenant exception for event delivery, and S02 has no separate consumer role. Nothing is built until the security reviewer has approved the role design and it has been shown on the pinned PostgreSQL that the relay role cannot read business data. |
| **D-27** New connection strings | Q-139 | Allowed. This amends "exactly three" in S01-ratified §8.2. Each new string is named, with its role and its limits, in a dated section that the owner appends to this record **before** the migration that needs it. The three existing strings keep their names and limits. |
| **D-28** Resume from an early pause | Q-140 (related: Q-52) | A goal paused while `accepted` or `awaiting_approval` cannot be resumed; the request is refused. It can be cancelled. This holds until the owner rules on the two extra transitions. |
| **D-29** Unknown event fields | Q-51 | Consumers accept unknown fields inside `payload` only. The envelope stays closed. Producers stay strict. |
| **D-30** Event storage | Q-141 | Two tables: a permanent `domain_events` ledger and `outbox_events` as the delivery queue. S02 deletes nothing from either. |
| **D-31** Event read cursor | Q-142 | The cursor is an opaque string in S02. Whether a separate per-goal counter stands behind it is decided before S03. |
| **D-32** Audit row | Q-143 | Written in the same transaction as the state change, never by a consumer afterwards. |
| **D-33** First consumer, automatic changes | Q-144 | The first consumer only proves delivery and dedupe. No goal changes state automatically in S02: every transition comes from a person's command. |
| **D-34** Command errors | Q-145 | Two new error codes: one for a transition that is not allowed, one for a stale version. Asking for the state a goal is already in (for example pausing a paused goal) succeeds, returns the current state and adds no event, and writes one audit record. A stale version is still refused. If the command body carries a `reason_code`, it takes only values from a fixed list, never free text; the security reviewer confirms the list. |
| **D-35** Supervisor resume | Q-146 | A supervisor may not resume a goal until step-up authentication exists. |
| **D-36** Refused commands | Q-147 | Each refused command writes one audit record with a reason from a fixed list. |
| **D-37** Idempotency purge | Q-67 | The purge job is built in S02 (retention 7 days, D-01 and D-23). It runs as its own role with DELETE on `goal_requests` only, granted by an operator step and never by a migration. The app role's DELETE allowlist stays empty. How the purge role reaches every tenant's rows under FORCE RLS is not ruled here: Q-74 (purge part) stays open, and its default applies (per-tenant runs or one narrow policy, either with security-reviewer approval). |
| **D-38** Which document wins | Q-148 | Where the blueprint and a ratified owner ruling disagree, the ratified record wins until the blueprint is amended. The rule in `AGENTS.md` that the blueprint wins over the kickoff is unchanged. |
| **D-39** Decision records | Q-149 | The architecture decision records that D-24 calls for and that do not exist yet are written in the first S02 design work. |
| **D-40** Process | Q-150 | Frozen records are listed in `docs/process/FROZEN.toml`, tickets live under `docs/process/`, and the orchestrator assigns ticket IDs. The list adds to S01-ratified §8.6 and never narrows it: a record that §8.6 freezes stays frozen whether or not it is listed. |
| **D-41** Security test numbering | Q-151 | S02 security tests are `S02-SEC-nn` in their own list file. One list per stage; IDs are never reused. |
| **D-42** Work from other areas | Q-152 | Documents and types only from other areas may be done during S02, after the core contracts are settled and never on the gate's critical path. |

## 2. Conditions carried over from the S01 sign-off

From `docs/evidence/S01_GATE.md` §11, in the owner's words: "before any S02 work is merged to main, agent sessions get their own GitHub account without admin rights, and main requires my approval (SR-54, SR-63)."

This blocks **merging** S02 work. It does not block design or work on a branch.

## 3. What this record does not decide

- The roadmap's other proposals stay proposals: the rows of its §5 that do not block the start, and every recommendation in its §4 that is not restated above. S02 designs may use them as a starting point and must say so.
- Nothing here changes what `AGENTS.md` authorizes. S02 sends no messages, calls no model, uses synthetic data only and provisions nothing.

## 4. Rulings on the S02 designs (D-43 … D-51), 2026-12-25

Appended 2026-12-25. Nothing above this section is changed.

- **Status:** D-43 … D-51 **RATIFIED**. Each can be changed later by the owner in an appended, dated section.
- **Source:** owner, 2026-12-25, via session chat. The orchestrator listed nine decisions in plain words with a recommended choice for each, and said that numbers 1 and 2 slightly change earlier rules and number 5 changes S01 behaviour. The owner answered: "Use all nine".
- **Designs:** `docs/architecture/S02_COMMAND_CONTRACT.md` and `docs/architecture/S02_DB_RELAY_DESIGN.md` at `d9d6674`; security review `docs/evidence/S02_SECURITY_REVIEW.md` §3 to §5.

| ID | No. | Question | Ratified rule |
|---|---|---|---|
| **D-43** Second permission check | 1 | Q-154 | On the command route, permission is checked a second time once the command is known: after the 422 parse and before the idempotency lookup. **Amends** the ratified check order (Q-71, S01-ratified §8 "Q-9" row and §8.2) for this route only. The order of every S01 route is unchanged. |
| **D-44** Key bound to one goal | 2 | Q-155 | The request fingerprint also covers the goal id, so a key reused on another goal is refused, under the three rules of SR-72 (contract §1.3). **Amends** D-01 for routes that carry a goal id. Fingerprints of `POST /v1/goals` are unchanged. |
| **D-45** Resume in S02 | 3 | Q-156 | Accepted: in S02 real goals can be paused and cancelled, but no resume can succeed through the product until S03. Resume success is tested with synthetic fixture goals only, and the gate evidence says so. |
| **D-46** Resume of a running goal | 4 | Q-157 | Refused. It is not a quiet success under D-34. The owner's words named `running` only. A goal in `planning` (also asked in Q-157) is refused as well, as the design default (contract §2.3 rule 6, the restrictive reading), until the owner rules otherwise. |
| **D-47** Agent and human in one login | 5 | Q-158 | A token that carries the `agent` role together with a human role is refused on every route. **Changes S01 behaviour**, where the roles were combined. Design default, not the owner's words: it is refused before any data is read, with one identical answer on every route; the designs name the step and code and define which roles count as human. |
| **D-48** Restricting policies | 6 | Q-159 | D-26's "one policy" means one policy that grants access. Further policies are allowed if they only restrict access. This ruling concerns the relay role of D-26. The purge role's pair of policies rests on D-37's default and the security reviewer's approval (review §4.1), not on this ruling. |
| **D-49** Quarantine release | 7 | Q-160 | Nobody may release a quarantined event in S02. The database enforces this for the relay role (policy `outbox_events_relay_no_release`) and for the app role (no UPDATE on `outbox_events`). |
| **D-50** Suspended tenants | 8 | Q-161 | Events of a suspended tenant are delivered in S02, because delivery only records that the event arrived. The owner decides again before S03. |
| **D-51** API and database together | 9 | Q-162 | The S01 API cannot create goals on schema 0003, so the API and the migration are updated together. Accepted only while everything runs locally. |

Not yet done, and needed from the owner: the dated section that names the two new connection strings (D-27), written from the final text of `S02_DB_RELAY_DESIGN.md` §1.6 (the SR-84 receipt changes the relay's column list). Migration 0003 is not written before it exists. The owner also adds the two new passwords to their own `infra/local/.env` (DB design OQ-9) before the new roles are used there.


## 5. New connection strings (D-27), 2026-12-25

Appended by the owner. Nothing above this section is changed. I approve these two new connection strings:

| Name | Role | May be given to | Limits |
|---|---|---|---|
| `REVENUEOS_RELAY_DATABASE_URL` | `revenueos_relay` | The relay process only | SELECT on 15 columns and UPDATE on 9 columns of `outbox_events` (`S02_DB_RELAY_DESIGN.md` §1.2), on unpublished rows only. Quarantined rows are read-only. An event can be marked published only with a delivery receipt that names a committed inbox row. No INSERT or DELETE, and nothing on any other table. At most 5 connections. |
| `REVENUEOS_PURGE_DATABASE_URL` | `revenueos_purge` | The purge command only | DELETE of expired `goal_requests` rows only. The DELETE is granted by operator step B after migration 0003, never by a migration. No SELECT, INSERT or UPDATE on any table. At most 1 connection. |

The three existing strings keep their names and limits. The relay process also receives `REVENUEOS_APP_DATABASE_URL` for the dispatcher (accepted risk SR-83, local S02 only).

## 6. The edge-413 exclusion in S02 (D-52, Q-173), 2026-12-25

Appended by the owner. Nothing above this section is changed, and S01-ratified §8.5 (Q-98 (SRQ-1)) stays as written.

**D-52.** The named exclusion of S01-SEC-80 is extended to S02. It covers the same three tests in `tests/gate_exclusions.toml` (`tests/acceptance/test_error_precedence.py::test_n5_edge_413_is_error_v1`, cases `content-length`, `chunked` and `chunked-lying-content-length`). They stay reported as EXCLUDED, never as passed. The compensating control is unchanged: S01-SEC-79, the API's own byte-counted 64 KiB limit, which is tested in every gate run. The expiry is unchanged: the first non-local deployment or G5, whichever comes first. The extension ends with S02. It does not carry over to S03: from `docs/evidence/S03_GATE.md` on, the exclusion is invalid unless the owner rules again.
