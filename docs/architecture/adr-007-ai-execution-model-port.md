# ADR-007: AI execution — OpenAI Agents SDK behind a model-abstraction port; mock by default

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author), AI Agent Engineer
- **Blueprint cross-reference:** §4 (Agents: OpenAI Agents SDK behind `ModelAgentAdapter`; LLM providers via gateway, mock by default), §5 ADR-011, §5 ADR-012 (versioned models/prompts/tools/evals), §6, §14, §15.2, §15.4

## Context

Agents need tool use, structured outputs, handoffs and tracing. Provider/SDK churn is high; data-use terms are unresolved (OPEN-05); S01–S03 must run without any paid model or API key.

## Decision

1. Define a **model-abstraction port** in the application layer (blueprint name `ModelAgentAdapter`): input = bounded typed task context; output = Pydantic-validated typed result + usage record. Exact interface owned by the AI Agent Engineer at S04.
2. **Adapters:**
   - `MockModelAdapter` — deterministic, fixture-driven, **default in all environments** unless explicitly configured.
   - `OpenAIAgentsAdapter` — uses the OpenAI Agents SDK; enabled only by explicit configuration after OPEN-05 and budget approval.
3. **Domain core does not import the OpenAI Agents SDK** (nor any model SDK). Only the adapter package does. An import-lint rule should enforce this.
4. Model calls run as Temporal Activities (ADR-003), never inside DB transactions, never with DB credentials or provider secrets in context.
5. Model output is a **proposal**; invalid schema ⇒ reject; references to evidence/tools are validated; any external effect becomes an `action_intent` through the gateway (ADR-005).
6. SDK-native tools/handoffs are registered only as thin wrappers over gateway-authorized tools; SDK features cannot widen capabilities.
7. Every run records agent version, model id, prompt revision, tool manifest version, policy version, tokens and cost; all are versioned releases (no silent hot-swap).
8. Budgets: per run/goal/tenant with atomic reservation (S04+). No model used for permission, consent, or transaction checks.
9. SDK tracing export to the vendor is **disabled by default** (C2/C3 data must not leave without contract) — restrictive default, Q-13.
10. **Not in S01:** no agents, no model calls, no API key required.

## Consequences

- Swapping provider/SDK touches only the adapter.
- Mock adapter enables deterministic tests and evals scaffolding.
- Some SDK conveniences (automatic tool loops) must be constrained or bypassed to keep the gateway authoritative.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Direct provider HTTP calls in domain code | Lock-in; violates dependency direction |
| LangChain/LangGraph | Larger surface; not selected by blueprint |
| Temporal OpenAI Agents integration | Optional future PoC (§23) |
| No abstraction (SDK everywhere) | Cannot run mock-by-default or swap providers |

## Security implications

Untrusted content is passed as quoted evidence, never as instructions. Injection eval suite (§11.4, §14.1) gates enabling any real adapter.

## Rollback plan

Revert configuration to `MockModelAdapter`; pinned prompt/model revisions restorable (`MODEL_REGRESSION.md`).

## Open questions

- OPEN-05 model provider and data-use terms.
- Q-13 SDK tracing default.
