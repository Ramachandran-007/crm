# Revenue OS — Local Coding-Agent Kickoff

**Authoritative specification:** `REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`  
**Current authorization:** Design, local code, synthetic fixtures and nonproduction tests only.  
**Not authorized:** Any production deployment, real campaign, real messages/calls, unapproved spending or access to private customer accounts.

## 1. Orchestrator/lead agent task

Read the full master blueprint before changing code. Confirm that the project is an **agent-native, chat/voice-first business operating system**, not a conventional CRM dashboard. Record any conflicts as ADR questions; apply the safest restrictive default. Do not pretend that merely producing documents or tests makes the application enterprise-ready.

Begin with S00 (product and security contracts), then S01 (transactional goal intake). Before coding, create a staged plan with owners, file ownership, execution commands, evidence requirements, and dependencies. Fork tasks to specialists only when files do not conflict.

## 2. Parallel workstreams for S00

| Worktree / agent | Task | Files to deliver |
|---|---|---|
| `worktrees/architecture` | Product charter, trust boundaries, C4/container diagrams, ADRs | `docs/product/PRODUCT_CHARTER.md`, `docs/architecture/adr-*.md` |
| `worktrees/domain` | Pydantic/JSON Schema contracts, lifecycle states, example events | `packages/contracts/`, `docs/contracts/` |
| `worktrees/security` | Tenant principal model, capability policy, privacy data map, adversarial test plan | `docs/security/THREAT_MODEL.md` |
| `worktrees/quality` | Acceptance tests before implementation | `tests/`, `docs/evidence/S01_TEST_PLAN.md` |
| `worktrees/frontend` | Responsive single chat/voice UX spec and device/browser matrix | `docs/product/UX_CONTRACT.md` |
| `worktrees/platform` | Local bootstrap and production target topology, no cloud provisioning | `infra/local/`, `docs/architecture/DEPLOYMENT_PROFILES.md` |

No agent modifies protected `main`; all work requires review. The orchestrator resolves schema conflicts before code is merged.

## 3. Stage S00 human sign-off

Ask the owner to confirm: first B2B pilot vertical, synthetic-data-only status, definition of a verified qualified meeting, contact channel disabled by default, policy approving roles, hosting/data-region requirements (defer if unknown), excluded actions, release status and security assumptions. Record sign-off in `docs/evidence/S00_GATE.md`.

**EXIT S00:** architecture/interfaces reviewed; threat boundaries named; test contracts written; no unresolved launch-permitting ambiguity.

## 4. Stage S01 implementation tickets

1. **ROS-001:** initialize pinned Python monorepo, GitHub CI, Docker Compose PostgreSQL, Makefile.
2. **ROS-002:** define `GoalCreateV1`, response and structured domain error schemas.
3. **ROS-003:** implement trusted synthetic tenant principal and deny unknown tenant context.
4. **ROS-004:** create Alembic migrations for `tenants`, `goals`, `goal_requests`, `outbox_events`.
5. **ROS-005:** implement goal creation + outbox in one database transaction.
6. **ROS-006:** implement scoped `GET` and documented 401/403/404/409/422 errors.
7. **ROS-007:** idempotency and concurrency correctness using database uniqueness.
8. **ROS-008:** integration tests against PostgreSQL plus restart/rollback/fault tests.
9. **ROS-009:** one-command demo, lint, types, test evidence, security review.
10. **ROS-010:** human teach-back and `docs/evidence/S01_GATE.md` sign-off.

**EXIT S01:** Valid POST returns `202`; replay does not duplicate; conflicting key returns `409`; forced error leaves no half-commit; tenant B sees none of tenant A; restart preserves data; CI + reviewer + human sign-off pass.

## 5. Required working methods

- Start every ticket with a design/contract sketch and negative cases.
- Build with mocks and synthetic data; use no real integrations initially.
- Respect typed Pydantic contracts; no model-to-SQL write path.
- Every external effect planned later must route through the policy/tool gateway.
- No agent may claim to have run a command or verified a result without actual output.
- Security reviewer is not the implementer; human can override only within legal/policy bounds.
- Collect evidence: commit SHA, commands, real output, service versions, failures and reviewer.
- If a tool is unavailable, mark the item **BLOCKED** with alternative, not PASS.

## 6. First prompt for your local lead agent

> Read `REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md` and this kickoff file completely. Do not write implementation code yet. Produce the S00 execution plan: a work breakdown with dependency graph, file ownership, ADRs, data contracts, threat model outline, exact initial test cases, and a list of questions requiring human authorization. Use restrictive defaults and synthetic examples. Then implement only S00 deliverables in independent worktrees, run any applicable static checks, assemble an evidence report, and stop at the S00 human acceptance gate. Do not move to S01 without explicit sign-off. After S00 approval, implement S01 in the order defined above. Never access production services, send messages, create paid resources, or merge/deploy without separate approval.

## 7. Expected status report format

```text
ISSUE:
STATE: NOT_STARTED | IN_PROGRESS | BLOCKED | REVIEW | PASS | FAIL
CHANGED FILES:
DESIGN DECISION / ADR:
SAFETY/SECURITY NOTES:
TEST COMMANDS EXECUTED:
ACTUAL OUTPUT / ARTIFACT:
NEGATIVE TESTS:
RISKS / GAPS:
REVIEWER:
HUMAN CHECKPOINT:
NEXT DEPENDENCY:
```

**No auto-promotion to live/enterprise readiness.** Follow the master blueprint's H0–H8 human release checkpoints, including external contact legality, tenant isolation, model evaluations, recovery, independent review and customer acceptance.
