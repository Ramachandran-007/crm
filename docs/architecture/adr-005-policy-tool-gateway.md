# ADR-005: Policy decision point and tool gateway for every external effect

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author), Security reviewer
- **Blueprint cross-reference:** §5 ADR-005 (gateway + PDP enforce grants — never bypass), §5 ADR-009 (sandbox-only outbound), §5 ADR-011 (no unrestricted model egress/shell/DB credentials), §3.2 MANDATORY note, §6.3, §8.2–8.3, §11.2–11.4, §12.4

## Context

Models are manipulable by untrusted input (prompt injection via web, email, transcripts, MCP tool descriptions). If a model can write SQL or call providers directly, any injection becomes a data breach or unauthorized outreach.

## Decision

1. **No model-to-SQL writes.** Models return typed proposals (Pydantic-validated). Only domain services, via repositories, write canonical tables.
2. **All external effects go through the policy/tool gateway** (`packages/actions` dispatcher + `packages/policy` PDP). There is no other code path holding provider credentials.
3. Execution path (§6.3): model proposal → schema validation → `action_intent` persisted (no effect) → PDP decision (tenant, principal grant, agent capability, risk tier, consent, suppression, budget, destination, time window) → approval if required → **PDP re-check immediately before dispatch** → adapter call with stable operation key → receipt / `unknown` → reconciliation.
4. PDP is deterministic and **deny-by-default**; independent of model and prompt. Starts as application code with declarative policy bundles; OPA/Rego only when justified.
5. Agents hold no DB credentials, shell, cloud secrets, or unrestricted egress. Capability tokens are short-lived, bound to tenant/task/action, and cannot be minted by a model.
6. Tool inputs strictly validated (type, length, URL/SSRF rules, destination, attachments, amounts).
7. MCP servers, if ever used, sit behind the gateway; tool descriptions never confer permission.
8. Ambiguous provider outcomes become `unknown`; **no blind retry**.
9. **S01:** no gateway is implemented and no external effect exists. `execution.outbound_enabled: true` is rejected with 422 `validation_failed`. Sandbox-only outbound applies from S07 until G5 gates pass.

## Consequences

- Every new tool requires a typed schema, PDP rule, risk tier and negative tests before enablement.
- Additional latency per tool call; acceptable.
- Kill switches are implemented as PDP restrictions checked at dispatch.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Model-native function calling directly to providers | Bypasses deterministic authorization |
| Guardrails inside prompts only | Not an enforcement boundary |
| Per-adapter ad-hoc checks | Inconsistent; un-auditable |

## Security implications

The gateway is the highest-value target: separate worker queue (`outbound_high_trust`), separate credentials scope, audit of every decision. Security reviewer must not be the implementer.

## Rollback plan

None for the principle (reversal trigger: never). Implementation (in-app PDP vs OPA) may change behind the same interface.

## Open questions

- Q-14 whether S01 `outbound_enabled: true` returns 422 or 403 (convention: 422; applied).
- OPEN-02 contact legality before any real channel.
