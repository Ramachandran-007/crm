# AGENTS.md — Local agent operating policy (Revenue OS)

Authoritative spec: `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` (master)
and `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md` (work order). When they conflict,
the master blueprint wins and the conflict is recorded as an ADR question.

**Authorized:** design, local code, synthetic fixtures, nonproduction tests.
**Not authorized:** production deployment, real campaigns, real messages or calls,
cloud provisioning, paid model spend, private customer data, merging to `main`.

Rules (blueprint §18.4, kickoff §5):
- Work only on the assigned issue and owned paths. Do not edit another agent's files.
- Contract first: design sketch and negative cases before implementation.
- Synthetic data and mocks only. No model-to-SQL write path.
- Every future external effect routes through the policy/tool gateway.
- Never claim a command ran or a test passed without actual output. If a tool is
  unavailable, mark the item BLOCKED with an alternative, never PASS.
- The security reviewer is never the implementer.
- No stage advances without the human gate (`docs/evidence/SXX_GATE.md`).
- Apply the safest restrictive default when the spec is ambiguous.
- Frozen records are never edited (owner ruling, S01-ratified §8.6): signed or ratified decisions
  and gates, issued review sections, evidence logs, S00 deliverables. Decision records grow only by
  appending dated sections; new question IDs go into the mapping table in `ADR_QUESTIONS.md`.
