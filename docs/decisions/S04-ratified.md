# S04 Ratified Decision Record (D-61 … D-68)

- **Source:** owner, 2026-12-27, via session chat. The orchestrator put eight points to the owner in plain words, each with a recommendation and what follows from a "no" (`docs/architecture/S04_PLANNER_DESIGN.md` §22). It then sent a correction of point 1, because the first text left out the new rights of the watcher program, and later a note on what else the AI part reads. It repeated all eight in one short list and asked: "Shall I use my recommendation for all eight S04 decisions, with the corrected point 1?" The owner answered: "Use all eight".
- **Status:** D-61 … D-68 **RATIFIED**. Each can be changed later by the owner in an appended, dated section.
- **Written by:** the orchestrator, from that answer. "What the owner was asked" gives the points as the owner read them in the chat, shortened. "Rule for the work" is the orchestrator's exact wording, taken from the design; the owner has not been shown that column.
- **Binding for:** every agent working on S04. `S01-ratified.md` (D-01 … D-25 and its §8), `S02-ratified.md` (D-26 … D-52) and `S03-ratified.md` (D-53 … D-60) stay in force; this record adds to them.
- **Growth rule:** append-only (S01-ratified §8.6). Nothing below is edited after it is committed.

## 1. Rulings

| ID | Point, question | What the owner was asked, and accepted | Rule for the work |
|---|---|---|---|
| **D-61** Access of the AI part and the watcher | 1, Q-180 | The AI part gets its own small database access. It can read goals that are being worked on at that moment, for any customer, with their plan, tool results and the customer's spending limit, and save the AI's answers. It can't change goals, budgets or rights. The watcher program from S03 also sees whether an AI call has been settled, when its time runs out, and what state a goal had before a budget pause; no amounts and no texts. It may restart the work for a closed goal, only to record the money of a call that was still open. | Section 2. |
| **D-62** No real AI provider | 2, Q-181 | Leave out all code for a real AI provider until the owner has chosen one and approved spending. | S04 has the port and the mock adapter only: no provider SDK, no key, no switch, no network connection. The real adapter needs OPEN-05, a spending approval and a new ruling. |
| **D-63** Resume after a budget stop | 3, Q-182 | One business owner may let a goal go on when there is budget again. Supervisors not yet, AI never. | `paused_budget` is left by resume only through the audited command of one human `business_owner` of the tenant, only with budget available, back to the previous state (Q-86, S01-ratified §8.5). Cancel and the 7-day cancel stay as ruled. |
| **D-64** The customer's own limit | 4, Q-183 (completes Q-85) | If a customer enters a lower limit than 500 rupees per goal, the lower one counts. | Remaining = minimum of goal cap, the request's `max_model_spend_minor`, tenant day and global month. It can only lower a cap. |
| **D-65** Deadline | 5, Q-184 (extends D-56) | The deadline also ends goals that are running or blocked. A test goal with all its tasks done ends as "failed" too, because nothing is shown as "completed" yet. | From `running` and `blocked` as well, reason `deadline_passed`, on database time. D-54 comes first. S04 never writes `completed`. |
| **D-66** Four basic rules | 6, Q-185 | Tools run only through a gate that says no by default; the AI model can be exchanged; no private text goes into logs; only people approve risky things. A right to use a tool is stored as a database entry, not as a signed "token". | Repo ADR-005, ADR-007, ADR-010 and ADR-011 are **accepted**. The grant is the insert-only run row (`adr-014-planner-details-s04.md`); this departs from the word "token" in blueprint §11.2 item 5. |
| **D-67** Upload-size tests | 7, Q-173 (extends D-58) | The three upload tests stay excluded for S04 too, because they need an entry server that doesn't exist yet. The system's own size limit is still tested in every gate. | The same three tests, the same compensating control (S01-SEC-79) and the same expiry (first non-local deployment or G5) as in D-52 and D-58. The extension covers S04 only: from `docs/evidence/S05_GATE.md` on, the exclusion is invalid unless the owner rules again. |
| **D-68** Required checks | 8, Q-186 (SR-132) | All GitHub checks, including the new S04 crash test, become required before S04 is merged. One visit to the settings at the end. | The owner sets them before the S04 merge. Until then nothing is merged unless all hosted jobs are green on the last commit. |

The orchestrator defaults of the design (OD-1 … OD-22, its §21) are not rulings of the owner.

## 2. New connection string and new rights of the monitor (D-27, D-61), 2026-12-27

"Key" = `tenant_id`, `goal_id`, `phase`, `run_no`. A run is **open** from its reservation until its call is finished, and at most until its limit: end time ahead, and no `model_calls` row that is finished, was written by a settlement, or is older than 150 s, on database time.

### 2.1 `REVENUEOS_AGENT_DATABASE_URL`, role `revenueos_agent`

May be given to the agent worker only, never to a process that holds another string. LOGIN and no other attribute (no `BYPASSRLS`, `SUPERUSER`, `CREATEROLE`, `CREATEDB`, `REPLICATION`), member of no role, and no role a member of it. At most 5 connections. Defaults of the role, not rights: statement limit 15 s, lock limit 5 s, idle limit 15 s. Besides the tenant policy, every table has a restrictive policy for this role.

| Table | Right and columns | Rows |
|---|---|---|
| `agent_runs` | SELECT: key, `agent`, `agent_version`, `model_id`, `prompt_revision`, `release_hash`, `expires_at` | Only open runs |
| `goals` | SELECT: `id`, `tenant_id`, `status`, `deadline`, `goal_type`, `goal_spec`, `original_intent` | Only goals with an open run |
| `tenants` | SELECT: `id`, `status` | Only tenants with an open run |
| `goal_plans` | SELECT: `tenant_id`, `goal_id`, `plan_no`, `plan` | Only of goals with an open run |
| `tool_calls` | SELECT: key, `tool`, `arguments`, `result` | Only of goals with an open run |
| `model_calls` | SELECT: key, `claimed_by`, `started_at`, `finished_at` | Only calls started in the last 450 s |
| `model_calls` | INSERT: key, `claimed_by` | Only as `agent`, only for an open run with at least 150 s left |
| `model_calls` | UPDATE: `finished_at`, `outcome`, `refusal_code`, `tokens_in`, `tokens_out`, `answer` | Once, only its own claim, only within 150 s after it |

It never sees the text of a goal without an open run, who made a goal, a person's roles, what was spent, estimates, settlements, counters, decisions, events, the audit log or a stored model answer. Two things it can see: the customer's own spending limit, because it is a part of `goal_spec`; and, for up to 450 s, that a call was closed by a settlement without having been started. No other right on any table, and no DELETE.

The connecting process chooses the tenant itself. So somebody who has taken over the agent worker can read every goal with an open run, of any customer whose ID they know, and can finish those calls with invented answers or token counts.

### 2.2 `revenueos_monitor`, string `REVENUEOS_MONITOR_DATABASE_URL`: additions

The limits of S03-ratified §2 stay. Added, SELECT only, rows of all tenants:

| Table | New columns |
|---|---|
| `goals` | `interrupted_status` |
| `usage_settlements` | key, `outcome`, `created_at` |
| `agent_runs` | key, `expires_at` |

It never sees goal text, plans, tool data, model answers, token counts, amounts, estimates, counters, a person's roles, names or the audit log. No INSERT, UPDATE or DELETE.

New reason to start a workflow, besides D-53: a goal that is already closed, if one of its calls has no settlement 15 minutes after its end time. That workflow only records the money of the call and ends; it makes no model call and changes no goal. None is started for a goal with a quarantined event (D-59).

**Form.** As in S03-ratified §2: the orchestrator writes this section from the owner's answer to point 1. The owner has seen its content in plain words, not these tables. It is in force only with the owner's approving review of the pull request that carries it; until then it is a proposal. Migration 0005 may be written and tested on throwaway databases before that, but the role is not created in the owner's local database.
