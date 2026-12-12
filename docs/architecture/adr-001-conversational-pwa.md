# ADR-001: Conversational PWA client (Vue 3 + TypeScript)

- **Status:** Proposed
- **Date:** 2026-12-12
- **Deciders:** Owner (approver, pending), Architecture Agent (author)
- **Blueprint cross-reference:** §5 ADR-001 (agent-native conversational operation), §5 ADR-007 (PWA first), §1.2, §1.3, §4, §10.4–10.5
- **Repo numbering note:** this repository's ADR numbers differ from the blueprint §5 table; see `ADR_QUESTIONS.md` Q-01.

## Context

The normal operator must work through one conversation (text, later push-to-talk) on Windows and mobile, with no CRM forms, boards or dashboards (§1.2). Approvals, progress, evidence and a Pause/Stop control appear inline. Long-running work runs server-side; the UI need not stay open. A native app adds store distribution, MDM and two codebases without a demonstrated device need.

## Decision

1. The operator client is a single responsive **Vue 3 + TypeScript + Vite PWA**, served over HTTPS, installable in Chrome/Edge (Windows, Android) and usable as an ordinary browser page elsewhere.
2. The PWA is an **untrusted client**. It holds no authorization logic of record; it renders server-authored state, cards and receipts. Model text cannot forge approval cards, receipts or success badges (§10.4).
3. One canonical command path: chat text and (later) voice transcripts both submit the same typed intent API.
4. Progress: SSE while open; server state authoritative; reconnect backfills from last cursor.
5. Offline: cached non-sensitive shell and draft composition only; no offline approvals, sends, or secret storage.
6. Voice: push-to-talk, explicit gesture, visible transcript confirmation before medium/high-risk commands. Voice is never an identity or approval mechanism.
7. Exceptional admin/audit/incident functions use a separate restricted console/API (admin plane, see C4), not the operator workspace.
8. **Not in S01.** The PWA is built at S06. The UX contract is owned by the frontend agent (`docs/product/UX_CONTRACT.md`).

## Consequences

- One codebase covers the device matrix; iOS PWA capabilities (push, microphone persistence) are constrained and must be feature-detected (OPEN-06).
- All authorization tests target the API, never the UI.
- WCAG 2.2 AA is a target that requires real testing; not claimed.
- Push notifications carry no PII; details require authenticated fetch.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| Native iOS/Android + desktop apps | Higher cost; no device capability demonstrated as necessary; reversal trigger is a native-only capability or enterprise MDM mandate |
| React/Next.js | Viable; blueprint selects Vue 3 for developer skill alignment |
| Conventional CRM UI with chat panel | Violates §0.3 non-goal |
| WebRTC realtime voice from day one | Cost, privacy and compatibility untested; later feature flag |

## Security implications

Client-side checks are convenience only. CSP, safe rendering of tool/model output, link allowlist (§11.4). Session tokens never in local storage accessible to injected scripts (frontend/security agents to specify).

## Rollback plan

UI is a pure API consumer; replacing it does not affect domain state or contracts.

## Open questions

- Q-01 ADR numbering divergence.
- OPEN-06 support matrix for iOS/Android PWA.
- Cookie vs bearer token session model (affects CSRF requirement, §10.1) — security agent.
