# S03 Ratified Decision Record (D-53 … D-60)

- **Source:** owner, 2026-12-26, via session chat. The orchestrator put eight points to the owner in plain words, each with a recommendation and what follows from a "no" (`docs/architecture/S03_WORKFLOW_DESIGN.md` §16), repeated them in one short list and asked: "Do you accept all eight recommendations for S03?" The owner answered: "Use all eight".
- **Status:** D-53 … D-60 **RATIFIED**. Each can be changed later by the owner in an appended, dated section.
- **Written by:** the orchestrator, from that answer. "What the owner was asked" is the text of the list the owner answered. "Rule for the work" is the orchestrator's exact wording of it, taken from the design; the owner has not been shown that column.
- **Binding for:** every agent working on S03. `S01-ratified.md` (D-01 … D-25 and its §8) and `S02-ratified.md` (D-26 … D-52) stay in force; this record adds to them.
- **Growth rule:** append-only (S01-ratified §8.6). Nothing below is edited after it is committed.

## 1. Rulings

| ID | Point, question | What the owner was asked, and accepted | Rule for the work |
|---|---|---|---|
| **D-53** Monitor access | 1, Q-175 | A watcher program gets read-only access to IDs, states and times of all customers, but no content. It may also start a missing workflow. | Section 2. The monitor never ends a workflow and never writes to the database. It never starts a workflow for a goal with a quarantined event (D-59). |
| **D-54** Suspended tenants | 2, Q-161 (D-50 decided again) | A suspended customer's goals stand still until the customer is active again. | Events are still delivered, but the workflow does nothing for the tenant: no transition, no step, no `failed`. |
| **D-55** Resume from an early pause | 3, Q-140 (replaces D-28 in part) | A goal paused before its work started may be resumed. | `paused → accepted` is allowed for a goal that was paused in `accepted`. Who may resume does not change (D-35). Resume from a pause in `awaiting_approval` was not part of the question: D-28 stays for it. |
| **D-56** Deadline | 4, Q-176 | A goal becomes "failed" when its deadline passes, even while paused. | From `accepted`, `planning` and `paused`, reason `deadline_passed`, on database time. Nothing else writes `failed` in S03. D-54 comes first: a suspended tenant's goal fails only after the tenant is active again. |
| **D-57** No `completed` | 5, Q-177 | No goal shows "completed" in S03, because no real work is done yet. | After its synthetic steps a goal stays in `planning` until it is cancelled or its deadline passes. |
| **D-58** Upload-size tests | 6, Q-173 (extends D-52) | The exception for the three upload-size tests continues until the S04 gate. | The same three tests, the same compensating control (S01-SEC-79) and the same expiry (first non-local deployment or G5) as in D-52. The extension covers S03 only: from `docs/evidence/S04_GATE.md` on, the exclusion is invalid unless the owner rules again. |
| **D-59** Quarantine release | 7, Q-160 (D-49 goes on) | Releasing a blocked event stays forbidden. You can still pause or cancel that goal. | D-49 holds for S03. The later events of the same goal wait behind the blocked one. |
| **D-60** Event cursor | 8, Q-142 (D-31 decided) | A goal's version number is enough to mark the position in its event list. | No separate counter. The cursor stays an opaque string. |

The orchestrator defaults of the design (OD-1 … OD-11, its §15) are not rulings of the owner.

## 2. New connection string (D-27, D-53), 2026-12-26

| Name | Role | May be given to | Limits |
|---|---|---|---|
| `REVENUEOS_MONITOR_DATABASE_URL` | `revenueos_monitor` | The monitor process only; never to a process that holds another string | Role `revenueos_monitor`: LOGIN and no other attribute (no `BYPASSRLS`, `SUPERUSER`, `CREATEROLE`, `CREATEDB`, `REPLICATION`), member of no role, and no role a member of it. Rows of all tenants are visible only through one SELECT policy per listed table, `TO revenueos_monitor`. SELECT only, on these columns only: `outbox_events` (`id`, `tenant_id`, `aggregate_id`, `occurred_at`, `published_at`, `delivered_by`, `quarantined_at`), `consumer_inbox` (`tenant_id`, `consumer`, `event_id`), `goals` (`id`, `tenant_id`, `status`, `deadline`, `created_at`, `status_entered_at`), `tenants` (`id`, `status`). No goal text, no payload, no names, no `audit_log`. No INSERT, UPDATE or DELETE on any table. At most 2 connections. |

The strings of S01-ratified §8.2 and S02-ratified §5 keep their names and limits.

**Form.** D-27 asks that the owner appends this section. Here the orchestrator writes it from the owner's answer to point 1. The owner asked on 2026-12-25 not to be asked for pull requests, merges and pushes. The orchestrator reads that as covering this section as well. That is the orchestrator's reading, not a ruling. This section is in force only with the owner's approving review of the pull request that carries it; until then it is a proposal.
