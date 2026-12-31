# Revenue OS — Privacy Data Map, addition for S04

| Field | Value |
|---|---|
| Document | `docs/security/PRIVACY_DATA_MAP_S04.md` |
| Status | **DRAFT, NOT LEGALLY REVIEWED, NOT SIGNED** (as the document it adds to) |
| Adds to | `docs/security/PRIVACY_DATA_MAP.md`. That one is a frozen S00 deliverable and stays as it is |
| Adds these rows | To its section 2 (detailed inventory): eight tables, three columns, one test file and the log fields of S04. In its section 3 it makes three outline rows exact: `agent_runs`, `usage_ledger`, "Model provider request/response" |
| Source | Migration 0005, `docs/decisions/S04-ratified.md` section 2, `docs/architecture/S04_PLANNER_DESIGN.md` sections 4.3, 4.4, 13 and 14 |
| Finding | SR-138 (`docs/evidence/S04_SECURITY_REVIEW.md`) |

Classes, legal notes and open questions are those of the main document. **Every retention period is a proposal, `OWNER DECISION REQUIRED`.** S04 uses synthetic data only. The fields are treated as if they were real.

## 1. Who reads

A person never reads these tables directly. The API shows status, events and reason codes of a goal. It has no route for a plan, a tool result, an answer or an amount.

| Reader | What it is | Limits |
|---|---|---|
| App | The API and the activity worker, database role `revenueos_app` | One tenant per transaction (row security). May read all columns below |
| Agent | The agent worker, role `revenueos_agent` | Only the columns named below, and only while a model call of that goal is open (S04-ratified §2.1). It chooses the tenant itself: whoever takes over this process can read every goal with an open call |
| Monitor | The monitor, role `revenueos_monitor` | All tenants, but only IDs, states and times (S04-ratified §2.2) |
| Relay, purge | Roles `revenueos_relay`, `revenueos_purge` | Nothing in these tables |
| Inspector | Test role `revenueos_qa_inspector` | Test database only, read only |
| Operator | Superuser of the database, over the socket of its container | Everything. Only for the operator steps |

"Key" is `tenant_id`, `goal_id`, `phase`, `run_no`. It says which call of which goal it is, for example "task 1, call 2, attempt 1".

## 2. The eight new tables

All of them are in PostgreSQL only. None of their content goes to Temporal, to an event, to a log or to an outside service, except the values named in section 4.

### 2.1 `agent_runs`: a model call that was reserved

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| Key, `created_at`, `expires_at` | Internal-Tenant | Which call, and until when it counts | With goal | App; Agent (without `created_at`); Monitor (without `created_at`) |
| `agent`, `agent_version`, `model_id`, `prompt_revision`, `release_hash` | Internal | Which program and which prompt were used | With goal | App, Agent |
| `rights` | Integrity-Critical | What this call was allowed to do | With goal | App |
| `estimate_minor`, `day_start`, `month_start` | Internal-Tenant | Money that was reserved, and in which day and month it counts | With goal | App |

**The prompt is not stored.** The row holds only its version and hash.

### 2.2 `model_calls` and `usage_settlements`: what the model answered, and what counts

These two belong together. `model_calls` is written by the agent worker, which is not trusted. **An answer and its token counts are used only if the settlement of the same call says `measured`.** Whoever exports, shows or evaluates `model_calls` must join `usage_settlements`; alone it can show an answer that never counted.

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `model_calls`: key, `claimed_by`, `started_at`, `finished_at` | Internal-Tenant | When a call ran, and who closed it | With goal | App; Agent (calls started in the last 450 s) |
| `model_calls.outcome`, `refusal_code` | Internal-Tenant | Usable or not, as a code | With goal | App |
| `model_calls.tokens_in`, `tokens_out` | Internal-Tenant | Size of the call, for its price | With goal | App |
| `model_calls.answer` | **Confidential-Tenant** | The plan or the next step, in a closed form: codes, numbers and names of tools | With goal | App |
| `usage_settlements`: key, `outcome`, `created_at` | Internal-Tenant | How the call ended | With goal | App, Monitor |
| `usage_settlements.reserved_minor`, `charged_minor` | Integrity-Critical | Money that was charged. Never changed afterwards | With goal; later the rule for financial records (legal/tax) | App |

An answer has no field for free text, so it cannot hold a name or an address. An answer that was refused is not stored, only its code.

### 2.3 `goal_plans`, `tool_calls`, `policy_decisions`: what was planned, allowed and done

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `goal_plans`: `tenant_id`, `goal_id`, `plan_no`, `created_at` | Internal-Tenant | Which plan is in force | With goal | App; Agent (without `created_at`) |
| `goal_plans.plan` | **Confidential-Tenant** | The accepted plan, without free text | With goal | App, Agent |
| `tool_calls`: key, `tool`, `created_at` | Internal-Tenant | Which tool ran | With goal | App; Agent (without `created_at`) |
| `tool_calls.arguments` | Internal-Tenant | In S04 only a number of rows | With goal | App, Agent |
| `tool_calls.result` | **Confidential-Tenant; from S05 on it may contain Personal** | What the tool found. In S04: goal type, industry, `region` and numbers of the goal, or invented companies. `region` is text that the customer typed | With goal | App, Agent |
| `policy_decisions`: key, `decision_phase`, `decision`, `reason`, `tool`, `tier`, `policy_version`, `arguments_hash`, `created_at` | Integrity-Critical | Why a tool was allowed or refused. Holds a hash of the arguments, not the arguments | With goal; not shorter than the audit log | App |
| `policy_decisions.actor_type`, `actor_id` | Internal | Always an agent and its version, never a person | As above | App |
| `policy_decisions.on_behalf_of` | **Personal** (pseudonymous ID of the person who made the goal) | Accountability | As above | App |

### 2.4 `spend_days` and `spend_months`: the counters

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `spend_days`: `tenant_id`, `window_start`, `used_minor` | Internal-Tenant, Integrity-Critical | Money used by one customer on one day | Not tied to a goal. Proposal: as financial records (legal/tax) | App (own tenant) |
| `spend_months`: `window_start`, `used_minor` | Internal, Integrity-Critical | Money used by **all** customers together in one month. Has no tenant and names none | As above | App, in the context of any tenant |

`spend_months` is the only new table that is not separated by tenant. The API never shows its value. A customer can notice at most that the month is used up, from the answer 429 and its long waiting time.

## 3. New columns in older tables

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `goals.requested_roles` | **Personal** (roles of the person who made the goal, together with `requested_by`) | A tool needs a right that this person had when they made the goal | With goal | App. Not Agent, not Monitor |
| `goals.interrupted_status` (since S02; new reader in S04) | Internal-Tenant | State to go back to after a pause | With goal | App; from S04 on also Monitor |
| `tenants.effect_lock` | Internal | Always `false`. Only permits a lock on the row | Life of tenant | App |

**New reader of an old field:** `goals.original_intent`, the free text of a person, and `goals.goal_spec` can be read by the Agent while a model call of that goal is open. The text goes into the request for the plan, and not into the requests for the tasks. The tasks get `industry` and `region`.

## 4. Outside the tables

| Data | Class | Where | Retention proposal | Who can read |
|---|---|---|---|---|
| Request to the model (contains the goal's text) | Confidential-Tenant; may contain Personal | Only in the memory of the agent worker | Until the call ends | Agent |
| Request record of the mock, `REVENUEOS_MOCK_REQUEST_LOG` | Confidential-Tenant (synthetic) | A file with mode 0600 in the temporary folder of a test. **Profile `test` only**: every other profile refuses to start with this setting | Deleted with the folder of the test. Never copied into evidence, a CI artifact or a report | The test |
| New log fields: `phase`, `run_no`, `agent`, `decision`, `reason_code`, `limit_kind`, `charged_minor`, `count` | Internal-Tenant | Log of our own programs | As application logs in the main document | Developers (local), SRE (later) |
| Temporal | Internal-Tenant | Tenant ID, goal ID, phase, run number, versions and codes. No amount, plan, tool data or text | As the history of the workflow | Workflow service |
| Model provider | — | **None in S04** (D-62). No goal text leaves this computer. A real provider is an outside processor and needs its own rows here, the provider's terms (OPEN-05) and legal review before the first call | — | — |

## 5. Deletion

- **S04 deletes nothing from these tables.** No role of a running program has the right to delete a row in them. The purge command deletes expired `goal_requests` only.
- **"With goal" means:** the rows are kept as long as the goal they belong to, and are deleted together with it. No program deletes a goal today, and no period is decided. Until the owner has ruled, everything stays.
- **When goals are deleted one day,** the foreign keys force the order: `usage_settlements`, `model_calls`, `tool_calls`, `policy_decisions`, `goal_plans`, `agent_runs`, then the goal. A goal cannot be deleted while one of these rows exists, so nothing is left behind without its goal.
- **The counters keep the sums.** `spend_days` and `spend_months` do not point to a goal, so money that was spent stays counted when a goal is deleted.
- **Erasing a person's data** (WF-12) concerns, from S04 on, also `goals.requested_roles`, `policy_decisions.on_behalf_of` and `tool_calls.result`, besides `original_intent` and `requested_by`.

## 6. Open points

- `OWNER DECISION REQUIRED`: every retention period above. The one for money (`usage_settlements`, `spend_days`, `spend_months`) also needs a legal or tax answer.
- **S05:** the first tool that reads real companies or contacts changes the class of `tool_calls.result` to Personal, and the Agent then reads personal data. That needs a new row here and a new review before the tool is built.
- **First real model provider:** see section 4, last row.
