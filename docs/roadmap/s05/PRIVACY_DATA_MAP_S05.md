# Revenue OS — Privacy Data Map, addition for S05

| Field | Value |
|---|---|
| Document | `docs/security/PRIVACY_DATA_MAP_S05.md` |
| Status | **DRAFT, NOT LEGALLY REVIEWED, NOT SIGNED** (as the documents it adds to). Written before migration 0006, so names of columns are those of the design; it is checked against the migration before that is merged |
| Adds to | `docs/security/PRIVACY_DATA_MAP.md` (frozen) and `docs/security/PRIVACY_DATA_MAP_S04.md`. Both stay as they are |
| Adds these rows | Nine tables, a lock table (`tenant_locks`), new content in three tables of S04, another way to clean up a fourth, two API routes, the files of the evaluation |
| Source | `docs/architecture/S05_RESEARCH_DESIGN.md` §5, §6, §8 (with §8.6), §9.4, §11 to §13; `docs/decisions/S05-decisions.md` section 4 |
| Asked for by | SR-138 (`docs/evidence/S04_SECURITY_REVIEW.md`) and the open point "S05" of the S04 map |

Classes, legal notes and open questions are those of the main document. **Every retention period is a proposal, `OWNER DECISION REQUIRED`.** S05 uses invented companies only (D-13). The fields are treated as if they were real.

**No field is meant for a person's data.** A document with an e-mail address or a phone number is refused as a whole. **This is not a guarantee:** a person's name in plain text is not recognised reliably. With the invented documents there is none. For a real source see section 7.

## 1. Who reads

**New in S05: people see content of these tables, through the API** (section 5). In S04 the API showed only states, events and codes.

| Reader | What it is | Limits |
|---|---|---|
| App | The API and the activity worker, database role `revenueos_app` | One tenant per transaction. Reads and inserts, never changes or deletes. In `tenant_locks` it reads and locks the row of its tenant (section 2.5) |
| Agent | The agent worker, role `revenueos_agent` | **No right on the nine tables.** It sees names and passages as tool results, while a call of that goal is open. It chooses the tenant itself: whoever takes over this process can read them for every goal with an open call |
| Monitor, relay, purge | Roles `revenueos_monitor`, `revenueos_relay`, `revenueos_purge` | Nothing in the nine tables and in `tenant_locks` |
| People | Owner, supervisor and security of the tenant, through the API | Facts, quotes and results of their own tenant. No whole document |
| Inspector | Test role `revenueos_qa_inspector` | Test database only, read only |
| Operator | Superuser of the database, over the socket of its container | Everything. Only for the operator steps |

"Run" is `phase` and `run_no`: the model call that led to the row. `created_at` is in every table with a tenant: Internal-Tenant, same retention as its row.

## 2. The nine new tables

All of them are in PostgreSQL only.

### 2.1 `source_documents` and `goal_documents`: what was read

The first holds a text once per tenant. The second holds one row for each time a goal read or refused a document.

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `source_documents`: `tenant_id`, `id`, `content_sha256` | Internal-Tenant | Which text, and proof that it is unchanged | As long as any goal uses it | App |
| `source_documents.content` | **Confidential-Tenant. Treat as Personal as soon as a source is real** | The text as it was read, at most 1,100 bytes. Every quote is checked against it | As above | App; passages of it also Agent |
| `goal_documents`: `tenant_id`, `goal_id`, `doc_no`, `candidate_no`, `document_id`, run | Internal-Tenant | Which goal read which text for which account | With goal | App |
| `goal_documents.company_ref` | Internal-Tenant | Key of the company at the source, so that it is not read twice | With goal | App |
| `goal_documents.refusal_code` | Internal-Tenant | Why a document was not used. A code, never the text | With goal | App |
| `goal_documents`: `source_id`, `kind`, `licence_class` | Internal-Tenant | Where it comes from, and under which terms | With goal | App; People; `kind` also Agent |
| `goal_documents.address` | Confidential-Tenant | Address of the page, for the proof. Empty if the document was refused, because an address can hold a name | With goal | App, People |
| `goal_documents`: `published_at`, `retrieved_at`, `expires_at` | Internal-Tenant | Age of the information. `expires_at` means "no longer valid for a decision", **not** "deleted" | With goal | App, People; the age in days also Agent |
| `goal_documents`: `instructions_suspected`, `marked_by`, `identity_conflict` | Integrity-Critical | The text looks like it gives orders, or points to two companies | With goal | App |

### 2.2 `organizations` and `organization_identifiers`: which company

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `organizations`: `tenant_id`, `id` | Internal-Tenant | The company within one tenant. Never shared between tenants | As long as any goal uses it | App |
| `organizations`: `name`, `name_key` | Confidential-Tenant. **Can be Personal with real data:** a firm can carry the name of its owner | Name of the company, at most 80 bytes; the second is the same name in a form for comparing | As above | App, People, Agent (`name`) |
| `organization_identifiers`: `kind`, `value`, `organization_id` | Confidential-Tenant. **Can be Personal with real data** (one-person firm) | Register number or domain, to recognise the same company | As above | App |

### 2.3 `goal_candidates` and `evidence_items`: the account and its facts

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `goal_candidates`: `tenant_id`, `goal_id`, `candidate_no`, `organization_id`, run | Internal-Tenant | Which companies a goal looked at. It shows whom a customer is interested in | With goal | App; the number also People and Agent |
| `evidence_items`: `tenant_id`, `id`, `goal_id`, `candidate_no`, `doc_no`, `passage_no`, `fact_no`, `span_start`, `span_end`, run | Internal-Tenant | Where exactly the fact stands | With goal | App; `id` also People |
| `evidence_items.quote` | **Confidential-Tenant. Treat as Personal as soon as a source is real** | The passage, word for word, at most 190 bytes | With goal; not longer than its document | App, People, Agent |
| `evidence_items`: `predicate`, `value_int`, `value_code` | Confidential-Tenant | The fact: industry, region, state of the company, number of employees, need. **No predicate about a person** | With goal | App, People, Agent |
| `evidence_items`: `found_by`, `finder_version`, `expires_at` | Integrity-Critical | Who found it, model or code, in which version, and until when it is valid | With goal | App, People |

### 2.4 `rubric_criteria`, `decision_criteria`, `qualification_decisions`: the result

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `rubric_criteria`: `rubric_version`, `criterion`, `predicate`, `required` | Internal, Integrity-Critical | Which criteria a result must meet. Has no tenant and names none | Not tied to a goal; as long as a decision names the version | App, in the context of any tenant |
| `decision_criteria`: all columns | Integrity-Critical, Confidential-Tenant | Which fact met which criterion, or why not | With goal | App; People, as reasons |
| `qualification_decisions`: `tenant_id`, `goal_id`, `candidate_no`, `id`, `rubric_version`, `release_hash`, run | Integrity-Critical | Which decision, by which rules and which program | With goal | App |
| `qualification_decisions`: `result`, `score`, `reasons`, `valid_until` | Integrity-Critical, Confidential-Tenant | The result for this account, and until when it counts | With goal | App, People |
| `qualification_decisions.evidence_snapshot_sha256` | Integrity-Critical | Hash over the facts that were used | With goal | App |

A result is about a company, never about a person. It is made by code, without a person. The human part of the evaluation (section 6) does not change a stored result.

### 2.5 `tenant_locks`: a row to lock, without content

Not one of the nine tables. It holds nothing about a company or a person. An effect locks the row of its tenant here, so that nobody has to lock `tenants` (design §8.6). In PostgreSQL only.

| Field | Class | Purpose | Retention proposal | Who can read |
|---|---|---|---|---|
| `tenant_locks.tenant_id` | Internal-Tenant | Whose effects wait for a change of the tenant's state | As the tenant. No program deletes a tenant, and no foreign key takes this row along: whoever deletes a tenant one day deletes this row too | App, its own tenant |
| `tenant_locks.effect_lock` | Internal | Can hold one value only (`false`). It stands here so that the app role may lock the row | As above | App, its own tenant |

**It takes the place of `tenants.effect_lock`,** the same field in a table of S04. That column goes with migration 0006.

## 3. New content in tables of S04

| Field | What changes | Class |
|---|---|---|
| `tool_calls.result` | Now holds **names of companies, passages, facts and quotes**, at most 4,096 bytes. **A second copy** of what stands in section 2 | Confidential-Tenant with invented data, as in the S04 map. **Personal as soon as a source is real** |
| `model_calls.answer` | Two new forms: numbers of documents, passages and facts, with codes. Still no field for free text | Confidential-Tenant, unchanged |
| `policy_decisions` | Two more tool names, and refusals of an answer. No content | Integrity-Critical, unchanged |
| `goal_requests` | Content unchanged. **Who deletes expired keys changes:** the clean-up program has no right on the table any more, it may only run one function of the table owner. The table owner can therefore read expired keys of every tenant; no program has that login | As in the main map, unchanged |
| `domain_events`, `outbox_events` | `goal.completed` with counts only. No name, no quote, no ID of an account | Internal-Tenant, unchanged |

The S04 map says that S05 turns `tool_calls.result` into Personal at "the first tool that reads real companies or contacts". The two tools of S05 read invented companies, so that moment has not come. It comes with the first real source (section 7).

## 4. Logs, workflow, model

| Data | What is in it |
|---|---|
| Logs | Codes, counts, versions and IDs. For a suspicious document: the group of the rule and the goal ID. **Never** a text, name, quote or address |
| Temporal | As in S04: IDs, versions and codes |
| Request to the model | Names and passages, only in the memory of the agent worker, until the call ends. **No provider in S05** (D-62): nothing leaves this computer |
| Network | None. The source is a file on the same computer |

## 5. What people see through the API

| Route | Shows | Class | For whom |
|---|---|---|---|
| `GET /v1/evidence/{id}` | One fact with quote, source, address, licence class, times and hash; or `not_confirmed` without the value | Confidential-Tenant | Persons of the tenant with `evidence.read`: owner, supervisor, security |
| `GET /v1/goals/{id}/accounts` | Number, name, result or `not_decided`, score, reasons, IDs of the facts; counts for the goal | Confidential-Tenant | The same, who also have `goal.read` |

Another tenant gets 404, the same as for an unknown ID. Quotes and names are text from outside: always JSON here, and plain text on a screen, never HTML.

## 6. Files of the evaluation

| Data | Class | Where | Retention proposal | Who can read |
|---|---|---|---|---|
| Profiles, documents and generator truth | Internal (invented) | `evals/` in the repository | Stay, as proof of the run | Everybody with the repository |
| Hidden templates | Internal, secret until the run | Outside the repository, only their hash in it. In the repository after the run | As above | QA and the orchestrator, before the run |
| The owner's value for the seed | Internal | Repository, after the freeze | As above | Everybody with the repository |
| **Links to acts of the owner and the domain reviewer** (review of the register, value, hashes of the label files, sentences) | **Personal:** a link leads to the account of a named person | Repository and gate record. The act itself is on GitHub | As the evidence of the gate | Everybody with the repository |
| **Label sheets of the two people** | **Personal:** they show how a named person judged | Repository or evidence folder. Proposal: "owner" and "domain reviewer" instead of names. **The link beside it still leads to the person's account** | As the evidence of the gate | Everybody with the repository |

## 7. Deletion, and what a real source would change

- **S05 deletes nothing from the nine tables and from `tenant_locks`.** No role of a running program has the right.
- **"With goal"** means what it means in the S04 map: no program deletes a goal today, and no period is decided.
- **Order, forced by the foreign keys,** when a goal is deleted one day: `qualification_decisions`, `decision_criteria`, `evidence_items`, `goal_documents`, `goal_candidates`, then the tables of S04 in their order, then the goal.
- **Documents and companies can belong to several goals of one tenant.** They go only when no `goal_documents` or `goal_candidates` row points to them. `organization_identifiers` goes before `organizations`.
- **Deleting one document** therefore means: its facts, the criteria and decisions that rest on them, its rows in `goal_documents`, and **the copies in `tool_calls.result`**, which no foreign key finds. The runbook gets this order, and it is tried once, as the owner of the tables, on a throwaway database.
- **Erasing a person's data** (WF-12): nothing in S05 is stored per person, so there is no key to search by. With invented data that is enough. With real data it is not.

**Before the first real source** (not before G5, D-13), all of this is needed: a new version of this map with Personal for `content`, `quote`, `name` and `tool_calls.result`; terms and licence of the source; a period per source; a way to find and erase a person in texts; legal review; and the rulings behind Q-214.

## 8. Open points

- `OWNER DECISION REQUIRED`: every retention period above (Q-198).
- A-09: people can type personal data into the text of a goal. Nothing in S05 changes that (Q-195).
- Names on the label sheets, and links to accounts: see section 6 (Q-192). The domain reviewer has to know this before they agree.
- Check of this map against migration 0006 before it is merged, column by column.
