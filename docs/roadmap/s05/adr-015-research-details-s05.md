# ADR-015: Details of evidence-based research in S05

- **Status:** Proposed (written 2026-12-30 with the S05 design; awaiting owner acceptance). The work follows it: decided by the orchestrator under the owner's instruction of 2026-12-30, open to the owner's objection at the S04 or S05 gate (`docs/decisions/S05-decisions.md`)
- **Date:** 2026-12-30
- **Deciders:** Orchestrator (author of the decision), research design agent (design)
- **Reviewed by:** Independent reviewer of the S05 design (two rounds, 2026-12-30; Appendix A of the design). The security reviewer's draft test list of 2026-12-31 led to version 0.4 of the design (its Appendix A.5). They read it, and their conditions are in version 0.4.1 (A.6). The binding list follows before code
- **Adds to:** repo ADR-005, ADR-007, ADR-012 and ADR-014. It changes none of these files
- **Departs from:** `S04_PLANNER_DESIGN.md` §5.5 and §8 in one point, for the new tools only (decision 6)

## Context

S05 is the first stage in which text from outside our own system reaches the model and influences a result. In S05 this text is invented, but it is treated as hostile. The blueprint asks for no fabricated decisive claims. S04 gives a gateway, a model port with a mock, and an agent process that is not trusted.

## Decision

1. **The model points, the code reads.** An answer holds only numbers and codes, for example "document 4, passage 7 states `employee_count`". Code cuts the quote from the stored document and reads the value from it. The model has no field for a value, a quote, a name, an address or a result.
2. **Fact and quote are one row, and the database checks the quote.** A row whose quote is not the named range of the stored document of the same account is refused. **The value is checked by code only:** when it is stored, before each decision, at each read and in the audit of the gate.
3. **Code decides about an account.** A versioned rubric gives the points. The model can make a result stricter, never better. The database refuses `qualified` without a company or without every required criterion.
4. **Storing facts and results is not a tool.** It is an internal write of our own service, in the transaction that uses the answer, after a check in the gateway (`review_step`). Blueprint §11.3 gives an internal update tier R1. We depart from that wording, because an R1 tool would be the first write right of an agent.
5. **The source is called inside the gateway's transaction. This holds only for a file on the same computer.** Blueprint §8.1 allows no external effect in a transaction. A real source needs its own activity, queue, egress rule and ADR, and an accepted repo ADR-009. The port stays, its place in the flow changes.
6. **An answer that is no use ends the task, if S04's records can show it.** For tasks with a new tool this holds for `cannot_do`, a tool request in the last call and the wrong kind of answer. The accounts become `needs_review`. An answer that breaks the schema, or a refused tool request before the last call, still blocks the goal after two attempts. Reservations, prices and numbers of attempts do not change.
7. **Documents are in PostgreSQL,** because the check of decision 2 needs them there and they are below 1 KB.
8. Everything else: `S05_RESEARCH_DESIGN.md`.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| The model copies the quote | It can change it. Then code must guess whether two texts are "the same" |
| The model gives value and result, a second model checks | Two opinions are no proof, and the mock proves nothing about either |
| Facts through a tool with tier R1 | A write right for an agent, for no gain |
| The database reads the value from the quote | The rules for numbers and languages would be SQL in a policy, hard to test and to change |
| Every useless answer ends the task | A broken answer is not stored. Only the number of failures would say that the task is over, which changes S04's rule for attempts. To be looked at again before a real model |
| Object store for documents | One more service and a second way to delete; the check in the database would be impossible |
| Own activity for the source now | More parts, without a source that needs them |

## Consequences

- **A mistake in the code that reads values is not caught by the database.** It is one shared function, with its own mutation test and an audit query.
- A real sentence that does not support the fact stays possible. Word lists catch known traps only. This is measured, shown to people and never claimed to be zero.
- A page that makes the model end its task costs the other accounts of that task too, up to four, and later ones may not be looked at. They become stricter or stay undecided, never better.
- With a real model, a page could still stop its own goal in the two ways of decision 6. It cannot make a wrong account `qualified` through them.
- A second rubric needs a reviewed migration. Before it, the version that a goal must use has to be fixed in the database, because the policy checks the rubric that the decision names.
- Connecting a real source or a real model is a decision of its own. Nothing here prepares it silently.

## Open questions

Q-192, Q-193, Q-196 and Q-199 need a person. Q-216 comes back before a real model, Q-214 before a real source. Q-215 (trust score) is undecided.
