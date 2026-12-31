# ADR-014: Details of the model port and the tool gateway in S04

- **Status:** Accepted (D-61, D-62 and D-66, `docs/decisions/S04-ratified.md`, 2026-12-27)
- **Date:** 2026-12-27
- **Deciders:** Owner (approver), workflow agent (design), orchestrator (author)
- **Reviewed by:** Security reviewer (`docs/evidence/S04_SECURITY_REVIEW.md` §1 to §5)
- **Adds to:** repo ADR-005 and ADR-007. Both files are frozen S00 deliverables and still say "Proposed"; the owner accepted them with D-66. This ADR changes neither.
- **Repo numbering note:** blueprint ADR-014 (observability) is repo ADR-010, not this file.

## Context

ADR-005 and ADR-007 fix the principle: tools only through a gateway that denies by default, and the model behind a port. S04 builds both for the first time, with the mock adapter only.

## Decision

1. **The grant is a row, not a token.** The right to use a tool is the insert-only run row in PostgreSQL, found by the gateway itself, never named by the agent side. It is bound to tenant, goal, phase, attempt, agent version, release and end time, and it is checked again directly before the effect. Blueprint §11.2 item 5 says "token"; the row has every property asked for there, and no signing key has to be protected.
2. **The process that talks to the model has its own database role** and can write only the result of a call that was reserved for it.
3. **Money is reserved before a call and settled after it,** in the database, before the answer is used.
4. **Only the mock adapter exists.** No provider SDK, no key, no switch.
5. Everything else: `S04_PLANNER_DESIGN.md`.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Signed capability token | A second source of truth beside the database, a key to protect, and a value that could end up in Temporal or in logs |
| The app role for the agent worker | Only program code would stop a manipulated model side from writing goals or budgets |
| Real adapter, switched off | A large dependency that cannot be tried without spending money |

## Consequences

- A gateway outside this database would need a token again. Then this ADR is decided anew.
- Before a real adapter: the key does not lie in the agent process, and the charged amount comes from a gateway, not from the agent process (SR-137).

## Open questions

Q-185 records the departure from the blueprint's wording; it is decided by D-66.
