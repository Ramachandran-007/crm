# ADR-009: Sandbox-only outbound until consent, integration and business gates pass

- **Status:** Proposed (written 2026-12-24 under D-24; awaiting owner acceptance)
- **Date:** 2026-12-24
- **Deciders:** Owner (approver, pending), Architecture Agent (author), Security reviewer
- **Blueprint cross-reference:** §5 ADR-009 (sandbox-only outbound until consent, integration and business gates pass; reversal trigger: gated controlled live pilot), §3.3, §4 (email/calendar and telephony rows), §10.2, §11.2 items 4, 8 and 12, §11.5, §12.1–12.4, §16.1 (G4, G5), §16.2 (S07, S08, S11), §16.5 (H5, H7), §22 OPEN-02
- **Repo numbering note:** this repository's ADR numbers differ from the blueprint §5 table (`ADR_QUESTIONS.md` Q-01, Q-113; `docs/decisions/S01-ratified.md` D-24). This file is repo ADR-009 and implements blueprint ADR-009; the equal number comes from the sequence, not from a rule.
- **Relation to ADR-005:** ADR-005 decides *how* an external effect is authorized (gateway, PDP, pre-dispatch re-check, `unknown`). This ADR decides *whether a real external effect may exist at all* at a given stage. ADR-005 item 9 states the S01 rule in one sentence; this ADR is its full record and changes nothing in ADR-005.

## Context

An unauthorized real message, call or booking cannot be taken back. It exposes the tenant and the platform to legal risk (contact legality is undecided, blueprint OPEN-02; DPDP and TRAI/DLT review is required before any channel goes live, D-16) and damages sender reputation. During the build, models, policy code and adapters will all be wrong at some point. The owner ruled deny-by-default for channels (D-16) and synthetic data only until G5 (D-13, Q-102). S01 has no policy engine, so the rule must hold there by simpler means.

## Decision

1. **Three outbound modes, tied to stage. There is no fourth.**
   | Mode | Stages | Meaning |
   |---|---|---|
   | **Disabled** | S01–S06 | No outbound code path exists. |
   | **Sandbox** | S07 until the gates of item 5 are signed (G4) | Full execution path (ADR-005), but no effect can reach a real third party. |
   | **Restricted live** | From G5 (S11), not before | Real actions only inside a signed scope, with a named approver. |
2. **"Outbound"** means any action that reaches, or changes state at, a third party: email, calendar invitation or booking, SMS, call, chat message, CRM or provider write, webhook sent by us. Read-only research egress is not "outbound" in this ADR; it is governed by ADR-005 items 5–6, blueprint §11.2 item 8 and D-13 (no ingestion adapter for real sources until G5).
3. **Disabled** means all of: no adapter or provider client in the code, no provider credential anywhere, no accepted request value that asks for outbound, and no connection from a Revenue OS process to a non-local host.
4. **Sandbox** means all of: recipients and accounts are synthetic; the adapter is an in-repository mock or a provider's designated test environment that delivers to nobody; sandbox credentials are separate from, and cannot be exchanged for, live credentials; every sandbox action still passes the whole ADR-005 path (intent, PDP, approval, re-check, receipt, reconciliation), so that the sandbox proves the controls and not only the adapter.
5. **Leaving sandbox needs three gate families, each a signed human artifact.** The families are the blueprint's words; their mapping to the §16.5 touchpoints below is proposed (see open questions):
   - *consent:* contact policy, lawful basis, recipient provenance, contact-eligibility evidence, suppression and opt-out proven (§11.5; H2);
   - *integration:* provider onboarding checklist complete (§12.2), webhook verification and reconciliation proven in sandbox, kill switches tested (§11.2 item 12; H6);
   - *business:* approved campaign, sender identity, customer contractual authorization, named legal/compliance approval (H5), then the pilot acceptance (H7).
   A model output, an agent report, a configuration value or a passing test suite never satisfies a gate.
6. **`outbound_enabled` is a statement of intent, never the authorization.** Per D-16 the control is the deny-by-default decision of the policy engine, not a flag. Enabling a channel is an audited owner action.
7. The mode is set per channel and per tenant. A channel that is not listed is disabled. Telephony stays deferred (blueprint §4).
8. **Fail closed.** If the mode, the gate record or the policy decision cannot be read, the answer is disabled.

## Rules that apply in S01 today

S01 is in mode **disabled**. No gateway, PDP, adapter, action table or kill switch exists: `packages/` holds only `contracts` and `persistence`, and migration `0001` creates only `tenants`, `goals`, `goal_requests` and `outbox_events`.

| # | Rule | Enforced by | Test that asserts it |
|---|---|---|---|
| 1 | `execution.outbound_enabled` is required and must be the JSON boolean `false` | `packages/contracts/src/revenueos_contracts/goals.py` (`GoalExecutionV1`: `StrictBool`, schema `const: false`, validator `_outbound_disabled`) | `packages/contracts/tests/test_goal_contracts.py::test_outbound_enabled_true_rejected`, `::test_outbound_enabled_must_be_strict_bool`, `::test_outbound_enabled_is_required`; `tests/contract/test_contracts_s01.py::test_ct006_outbound_enabled_true_is_rejected` |
| 2 | The API answers 422 `validation_failed` (Q-14) and writes no row | `apps/api/src/revenueos_api/http_checks.py` (`validate_goal`), called at step 8 of `post_goal` in `apps/api/src/revenueos_api/app.py` | `apps/api/tests/test_app_unit.py::test_validation_422s_on_fresh_keys`; `tests/acceptance/test_validation.py::test_acc040_outbound_enabled_true_is_422`; `tests/security/test_outbound_disabled.py::test_outbound_true_rejected_and_no_egress_e2e` (S01-SEC-58: `true`, `"true"`, `1`, `"false"`, `0`, `null`, missing) |
| 3 | Accepted, read and event shapes carry `outbound_enabled: false` only | `goals.py` (`GoalAcceptedV1`, `GoalReadV1`), `packages/contracts/src/revenueos_contracts/events.py` (`goal.created` payload) | S01-SEC-58 steps 2–3; `packages/contracts/tests/test_events_errors_approvals_packs.py::test_goal_created_payload_invalid` |
| 4 | The database refuses `true` even if the API were bypassed | `packages/persistence/src/revenueos_persistence/migrations/versions/0001_a07_tenant_tables_rls.py` (`CHECK (outbound_enabled = false)`) | `packages/persistence/tests/test_tenant_transaction_db.py::test_outbound_enabled_cannot_be_true` (SQLSTATE 23514) |
| 5 | No outbound client library is imported by the API package | `tests/ci/check_no_outbound.py` (allowlist empty; a change needs Security Reviewer approval) | `tests/ci/test_ci_checks.py::test_sec59_no_outbound_adapters_in_api`, `::test_sec59_self_test` (S01-SEC-59) |
| 6 | The running API opens no connection except to PostgreSQL and its own loopback clients | Absence of code; observed, not prevented | S01-SEC-58 step 4 (counting proxy sink receives 0 connections; `/proc` socket sampling every 200 ms) |
| 7 | No role holds an outbound capability; a client cannot supply one | `apps/api/src/revenueos_api/capabilities.py` (`ROLE_CAPABILITIES`: `goal.create`, `goal.read` only; role `agent` is empty) | `tests/acceptance/test_auth_and_tenancy.py::test_acc036_client_authority_fields_are_422` (case `capabilities: ["outbound.email.send"]`) |

Note on rule 2: by the ratified check order (Q-71) a request that reuses an idempotency key with a different body gets 409 before validation (`apps/api/tests/test_app_unit.py::test_pair_409_beats_validation_422`). Nothing is written in either case. Gate record: `docs/evidence/S01_GATE.md` lists A-03 as verified e2e locally, with the GitHub CI layer BLOCKED.

## Rules that bind later stages (S02 onward)

1. **S02–S06 stay disabled.** Rules 1–7 above stay green. Any new process (relay, worker, model gateway, research adapter) is added to the static scan and gets its own no-egress test before it merges. A stage that needs a network destination (model provider at S04, research source at S05) names it in an ADR and reaches it only through the gateway allowlist (ADR-005); that destination is not a contact channel and gives no outbound right.
2. **No contract version before S07 may accept `outbound_enabled: true`.** When a later version does, the DB `CHECK` is changed by a reviewed migration in the same change, and `true` only *requests* outbound; the PDP still decides per action.
3. **S07 enters sandbox only with a written contact policy** (blueprint §16.2 prerequisite) and an accepted ADR-005. Proposed: a sandbox adapter cannot be configured with a live endpoint or live credential; the live configuration is refused at startup in every profile except `pilot` and `production` (same pattern as `profile_safety.py`).
4. **Profiles:** `local` and CI use mocks only; `staging` uses provider sandboxes only and synthetic data (`DEPLOYMENT_PROFILES.md` §1, §3). No real recipient address or number exists in any environment before G5.
5. Proposed: **each sandbox action is labelled** as sandbox in its durable record and receipt. A sandbox receipt never counts as a verified outcome for a pilot or customer metric.
6. **Sandbox exit gates of blueprint S07/S08 apply as written:** no unauthorized or duplicate test send, `unknown` quarantined, opt-out wins the race, out-of-order webhooks safe.
7. **Leaving sandbox is one audited owner action per tenant and channel** (D-16). Proposed form: a record in `docs/evidence/` with the gate artifacts of Decision item 5, scope (audience, channel, rate, schedule, budget) and expiry. It is reversible at once by kill switch.
8. **R4 actions stay denied in every mode** (blueprint §11.3). No gate makes a prohibited action legal.

## Consequences

- The first real message is ten stages (S11) and several signed gates away; demos before G5 show simulated sends only and must say so.
- Every outbound feature is built twice in the plan: sandbox first, live later, with the same policy path.
- S01 code is simpler and its claim is narrow: "outbound cannot be requested or stored, and the API was observed to make no outbound connection".
- The rule set above becomes a regression suite that later stages may extend but not weaken without a new ADR.

## Alternatives considered

| Option | Reason not chosen |
|---|---|
| A feature flag or environment variable `OUTBOUND=on` | D-16 rejects a config flag as the control; one wrong deploy sends real messages |
| Live sends to an internal "safe" recipient list during build | Needs live credentials and sender identity before legal review; a list error reaches a real person |
| Accept `outbound_enabled: true` in S01 and ignore it | The server would silently correct client intent; stored data would claim something untrue |
| Policy-engine denial only, no contract or DB rule | No policy engine exists before S04; one layer only |
| Sandbox from S01 | No action model, suppression or approval exists to exercise; adds adapters with no control around them |

## Security implications

The sandbox/live boundary is a credential and configuration boundary: the main risks are a live credential in a sandbox profile, a sandbox that really delivers, and a gate treated as passed on an agent's word. The security reviewer of any change to rules 1–7 or to the mode logic is not its implementer.

## Rollback plan

None for the principle before G5. After G5 the reversal is the kill switch: a tenant, channel or global return to sandbox or disabled, which must be tested (blueprint §11.2 item 12). Relaxing a rule in "Rules that apply in S01 today" needs a new ADR and owner acceptance.

## Known gaps

1. **D-16 is not yet implemented as ruled.** It asks for deny-by-default *in the policy engine*. S01 has no policy engine; the rule holds through contract validation, a DB constraint and the absence of adapters. `S01-ratified.md` §5 records A-03 as verified at contract level with the policy-engine part OPEN (S04/S07).
2. **The static scan is narrow.** `check_no_outbound.py` scans `apps/api/src` and `apps/api/pyproject.toml` (19 files on 2026-12-24). It does not scan `packages/contracts`, `packages/persistence` or the root `uv.lock`. It is a denylist of module names, so raw `socket`, `asyncio` streams, `subprocess` and unlisted libraries pass. The root `uv.lock` does contain `httpx` (API dev extra), `requests` and `urllib3` (through `pip-audit` tooling); none is a runtime dependency of `revenueos-api`.
3. **Egress is observed, not blocked.** The API runs as a host process; no firewall, network policy or egress allowlist was found in `infra/local/` or the `Makefile`. S01-SEC-58 samples one API process for one test on Linux only, every 200 ms, and the proxy sink sees only proxy-aware clients. A short direct connection between samples would not be seen.
4. **Nothing of sandbox mode exists**: no adapter interface, action intent, suppression, approval, receipt or kill switch. Decision items 4–7 are untested design.
5. **Legal inputs are open:** contact legality (OPEN-02; threat model RR-09) and the DPDP/TRAI review have no signed result.

## Negative cases that must stay tested

- `outbound_enabled` = `true`, `"true"`, `1`, `"false"`, `0`, `null`, missing: 422 `validation_failed`, no `goals`, `goal_requests` or `outbox_events` row.
- Duplicate JSON key (`false` then `true`): 422, never "last key wins" (S01-SEC-54, `tests/security/test_input_limits.py::test_jcs_rejections`).
- Direct SQL insert with `outbound_enabled = true` as the app role: SQLSTATE 23514.
- A `goal.created` payload or read model with `outbound_enabled: true` fails contract validation.
- A body that supplies `capabilities: ["outbound.email.send"]`: 422, no write.
- A new import of an outbound client in API source fails the CI check; the check's own self-test must still fail on a planted `import smtplib`.
- The API process makes zero non-loopback connections while goals are created and read.
- From S07: live endpoint or credential in a sandbox profile refuses startup; a send without a signed gate record is denied; a sandbox receipt is not counted as a verified outcome; R4 denied in every mode.

## Open questions (IDs assigned in `ADR_QUESTIONS.md`, section of 2026-12-24)

Existing: Q-14 (422 vs 403, applied as 422), Q-109 (channels disabled by default, resolved by D-16), Q-102 (synthetic only until G5).

New, for the owner (Q-124 … Q-128):

- **Q-124.** Before S10, does "sandbox" allow a provider-hosted test account reached over the network from `local` or CI, or only in-repository mocks? Default applied: mocks only (`DEPLOYMENT_PROFILES.md`: local "None. Mocks only"); a provider sandbox account needs separate owner authorization, which `AGENTS.md` does not give today.
- **Q-125.** Is the list in Decision item 5 the complete definition of the "consent, integration and business gates", and which artifact file names in `docs/evidence/` record them? Default applied: H2, H5, H6 and H7 all required.
- **Q-126.** In which stage and contract version may `outbound_enabled: true` first be accepted? Default applied: not before S07, new contract version, DB constraint changed in the same reviewed migration.
- **Q-127.** Should the "zero non-loopback connections" test remain mandatory for every new process until a stage ADR names an allowlisted destination, and should a network-level egress block be added to `infra/local` to close gap 3? Default applied: yes to the first; the second is proposed, not decided.
- **Q-128.** Who owns widening the S01-SEC-59 scan to `packages/*` and the runtime dependency set (gap 2), and by which stage? Default applied: before the first new process in S02.
