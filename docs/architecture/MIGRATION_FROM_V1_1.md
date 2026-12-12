# Migration from Revenue OS v1.1 → v2 blueprint

- **Status:** **BLOCKED — v1.1 source documents not present in the repository.**
- **Required by:** blueprint §19.1 ("Record differences in `docs/architecture/MIGRATION_FROM_V1_1.md`; do not silently merge contradictory plans").
- **Author:** Architecture Agent (S00). No reconciliation has been performed.

## 1. Finding

A search of the repository at S00 found only:

- `docs/specs/REVENUE_OS_AGENT_NATIVE_MASTER_BLUEPRINT_V2.md`
- `docs/specs/REVENUE_OS_LOCAL_AGENTS_KICKOFF.md`
- `AGENTS.md`

The v1.1 inputs named in blueprint header and §19.1 are **absent**:

| Expected file | Present |
|---|---|
| `REVENUE_OS_ARCHITECTURE_V1_1.md` | No |
| `REVENUE_OS_EXECUTION_MANUAL_V1_1.md` | No |
| `SPRINT_01_AGENT_KICKOFF_V1_1.md` | No |
| CRM/voice-workflow video (visible diagrams) | No (and narration was never verified per §23) |

No content from v1.1 has been inferred or reconstructed. Until the files are supplied, **v2 is the sole design source** (consistent with §19.1: v2 is highest priority; v1.1 is historical only where consistent).

## 2. What would be reconciled (once files are provided)

For each item: record v1.1 position, v2 position, resolution (v2 wins unless an ADR says otherwise), and affected artifacts.

| # | Area | v2 reference | Reconciliation check |
|---|---|---|---|
| 1 | Product scope / first vertical | §0, §2.2, OPEN-01 | Did v1.1 target a different vertical (blueprint examples mix "manufacturing services" with pack `b2b_technology_services`)? |
| 2 | Architecture shape | §3.2, ADR-002 | Microservices vs modular monolith; container list |
| 3 | Workflow runtime | ADR-004/§4 | Was Temporal assumed in S01 in v1.1? v2 excludes it from S01 |
| 4 | Data model / DDL | §9.1–9.2 | Table names, `goal_requests` key scope, status enums, RLS coverage |
| 5 | Idempotency | §10.2, repo ADR-008 | Key scope (principal vs tenant), replay response, hash canonicalization |
| 6 | Error format | §10.2 (RFC 9457) vs S00 `ErrorV1` | Which format v1.1 used; client impact |
| 7 | Event envelope | §9.3 | Field names/versions; event type catalogue |
| 8 | Sprint plan and S01 acceptance | §16.2–16.3, §19.3–19.4 | v1.1 Sprint 01 brief acceptance cases to reuse after reconciliation (§19.1) |
| 9 | Release stages / gates | §16.1, §16.5 | G/H/S mapping |
| 10 | Security controls | §11 | Any v1.1 control dropped or weakened in v2 must be flagged, not silently removed |
| 11 | Toolchain / versions | §4 | Pinned versions in v1.1 vs "resolve at first PR" in v2 |
| 12 | Voice / UI | §1.3 | v1.1 voice ambitions vs v2 push-to-talk-later |
| 13 | AI agent roles | §6.1 | Agent list, capabilities, model provider |
| 14 | Terminology | GLOSSARY.md | Renamed concepts |

## 3. Rules for the reconciliation

- v2 wins on conflict; each conflict gets an entry in `ADR_QUESTIONS.md`.
- A v1.1 control that is **more restrictive** than v2 is kept pending owner decision (restrictive default).
- No v1.1 statement is treated as evidence of implementation (§23: v1.1 are design sources, not deployed systems).

## 4. Unblock condition

Owner places the three v1.1 files (e.g. under `docs/specs/v1_1/`) and assigns the reconciliation to the Architecture Agent.

`OWNER DECISION REQUIRED` (OD-14): supply v1.1 files, or formally declare v1.1 superseded so this document can be closed as "not applicable".
