# ADR-013: Workflow details of S03 (adds to ADR-003 and ADR-004)

- **Status:** Proposed (written 2026-12-26 with the S03 design; awaiting owner acceptance)
- **Date:** 2026-12-26
- **Deciders:** Owner (approver, pending), S03 designer (author), Security reviewer
- **Blueprint cross-reference:** §5 ADR-004 (Temporal), §5 ADR-005 (transactional outbox), §8.1, §9.6, §23
- **Repo numbering note:** this is **repo ADR-013**. It is not blueprint ADR-013 (human approval for risk), which is repo ADR-011.
- **Relation to other ADRs:** repo ADR-003 and ADR-004 are frozen records, so what S03 adds to them is written here. Neither is changed or replaced.

## Context

ADR-003 chose Temporal and left open the form of the workflow ID, which queues exist first, and how workflow code changes while goals run. ADR-004 left the consumers to later stages. S03 needs an answer to each. Details and probes: `docs/architecture/S03_WORKFLOW_DESIGN.md` (section numbers below refer to it).

## Added to ADR-003 (2026-12-26)

1. **Workflow ID:** `goal/<tenant_id>/<goal_id>`, both lower-case UUIDs, one workflow type `GoalWorkflow` (§2.1). The ID carries no authority: every activity checks tenant and goal again in PostgreSQL.
2. **One task queue, `goal_control`,** with two worker processes: one for workflow code, one for activities (§9). The other queues of ADR-003 item 5 come with the stages that need them.
3. **Versions:** a change to the order or kind of workflow commands goes behind `workflow.patched`. Recorded histories are replayed against the present code on every change (§10). Temporal's worker deployment versions are not used, because old workers would have to stay alive for up to a year; S10 looks at this again.

## Added to ADR-004 (2026-12-26)

4. **The consumer `workflow_starter` replaces `delivery_probe`** (§2.2). The relay still has exactly one live consumer. Receipts of `delivery_probe` stay, and still count when the relay checks that the previous event was processed (§2.5, SR-121).
5. The stage that adds a second consumer must first build delivery rows per consumer (S03-SEC-60).

## Alternatives considered

| Option | Reason not chosen in S03 |
|---|---|
| A workflow engine that keeps its checkpoints in PostgreSQL | It would save one service. But the blueprint and ADR-003 name Temporal, and ADR-003 wants workflow storage separate from the business database. Not probed in S03 |
| Temporal's plugin for the OpenAI Agents SDK | S03 has no agent and no model call. ADR-003 and ADR-007 list it as an optional later proof of concept (§23) |
| All queues of ADR-003 at once | Workers for work that does not exist yet |

## Consequences

- One queue means no separation by risk yet. The first stage with research, agents or outbound work must add its own queue.
- Every change of workflow code needs the replay test, and in S03 no patch branch and no history file is ever removed (OD-12); S10 decides how old ones are retired.
- PostgreSQL stays the only source of truth, so the choice of engine can still be changed (ADR-003, rollback plan).

## Open questions

None new.
