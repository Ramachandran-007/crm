# Desktop wireframes — 1366 × 768 CSS px (Windows Chrome / Edge PWA)

**Status:** DESIGN SKETCH / NOT IMPLEMENTED. See `../UX_CONTRACT.md`. Synthetic data only.

Layout ≥1024px: R1/R2 full width; conversation column (R3 + R4, max ~760px) on the left; right panel (~360px) hosts R5 active work and, on demand, R6 evidence/detail. The right panel is a **read-only pointer list, not a dashboard**.
Keyboard: Enter sends, Shift+Enter newline, Esc closes dialogs/panels. No single-key shortcuts.

---

## D1 — Empty state

```
+--------------------------------------------------------------------------------------------------------------+
| Revenue OS                                Acme Demo (tenant)                    ● Live   🔔 0   Priya ▾       | R1
|--------------------------------------------------------------------------------------------------------------|
| Nothing running                                                                        [ Pause ]  [ Stop ]   | R2 (disabled)
|--------------------------------------------------------------------------------------------------------------|
|                                                                          | ACTIVE WORK                       | R5
|   Tell me what you want to achieve.                                      |                                   |
|   I'll plan it, show you evidence, and ask before anything leaves        |   No active goals.                |
|   your organisation.                                                     |                                   |
|                                                                          |                                   |
|   Outbound contact is OFF unless your organisation approves it.          |                                   |
|                                                                          |                                   |
|   Try:  ( Find 30 qualified accounts in Tamil Nadu electronics mfg. )    |                                   |
|         ( What are my agents doing now? )  ( What did you spend? )       |                                   |
|                                                                          |                                   |
|                                                                          |                                   |
|--------------------------------------------------------------------------|                                   |
| [ Message Revenue OS…  (Enter to send, Shift+Enter for new line)     ]   |                                   | R4
|                                                            [🎤]  [Send]  |                                   |
+--------------------------------------------------------------------------------------------------------------+
```

## D2 — Goal submitted (accepted, running with live progress)

```
+--------------------------------------------------------------------------------------------------------------+
| Revenue OS                                Acme Demo (tenant)                    ● Live   🔔 0   Priya ▾       | R1
|--------------------------------------------------------------------------------------------------------------|
| 1 goal · Running                                                   [ Pause this goal ▾ ]  [ Stop ]           | R2
|                                                                    (▾ This goal | All my active work)        |
|--------------------------------------------------------------------------------------------------------------|
|                                         You · 10:02 · Sent              | ACTIVE WORK                         |
|        Find 30 qualified electronics manufacturers in Tamil Nadu and    | > TN electronics accounts           |
|        prepare an engagement plan. Don't contact anyone yet.            |   Running · 12/30 · updated 10:14   |
|                                                                         |   Outbound contact: OFF             |
| Revenue OS agent · 10:02                                                |                                     |
| +---------------------------------------------------------------+       |-------------------------------------|
| | CONFIRM GOAL · Research accounts                              |       | EVIDENCE ‹1›                         | R6
| | Target: Electronics manufacturing · Tamil Nadu, India         |       | Source: Approved directory (synth.) |
| | Success: 30 qualified accounts · Budget limit INR 200.00      |       | Retrieved 10:09 · Fresh             |
| | Deadline 31 Dec 2026 · Outbound contact: OFF                  |       | "…ISO 9001 certified PCB assembly…" |
| | ✓ Confirmed by you · 10:03                                    |       | (quoted external content)           |
| +---------------------------------------------------------------+       |                       [Close panel] |
| +---------------------------------------------------------------+       |                                     |
| | GOAL · Running                          Updates live · 10:14  |       |                                     |
| | 12 of 30 accounts researched · 4 need review                  |       |                                     |
| | Spent INR 41.20 of 200.00 · Next: qualify remaining accounts  |       |                                     |
| | Agent: "Most candidates are in Chennai and Coimbatore ‹1›‹2›" |       |                                     |
| | [Show evidence]  [What changed?]  [Pause this goal]           |       |                                     |
| +---------------------------------------------------------------+       |                                     |
|-------------------------------------------------------------------------|                                     |
| [ Message Revenue OS…                                                ]  |                                     | R4
|                                                           [🎤]  [Send]  |                                     |
+--------------------------------------------------------------------------------------------------------------+
```

## D3 — Approval card (R2, step-up required)

```
+--------------------------------------------------------------------------------------------------------------+
| Revenue OS                                Acme Demo (tenant)                    ● Live   🔔 1   Priya ▾       | R1
|--------------------------------------------------------------------------------------------------------------|
| 1 goal · Waiting for your approval                                 [ Pause this goal ▾ ]  [ Stop ]           | R2
|--------------------------------------------------------------------------------------------------------------|
| +---------------------------------------------------------------+       | ACTIVE WORK                         |
| | APPROVAL REQUIRED · Risk R2 (external, bounded)                |       | > TN electronics accounts           |
| | Expires 18:00 today (in 7h 12m) · Policy policy@0.1.0          |       |   Waiting for approval              |
| |---------------------------------------------------------------|       |-------------------------------------|
| | What        Send 3 drafted emails via sandbox email            |       | RECIPIENTS (3)                      | R6
| |             "Authorize only these exact drafts to these        |       | 1. a.kumar@example.test             |
| |              verified recipients"                              |       |    Example Components · ‹2›         |
| | Why         Accounts scored qualified for goal                 |       | 2. s.raman@example.test             |
| |             "TN electronics accounts"                          |       |    Sample Circuits · ‹3›            |
| | Evidence    ‹1› ‹2› ‹3›                                         |       | 3. m.iyer@example.test              |
| | Impact      Emails cannot be recalled once accepted by the     |       |    Demo PCB Works · ‹4›             |
| |             provider.                                          |       |                                     |
| | Recipients  3 · Email   [View recipients]  [View drafts ▾]     |       | DRAFT 1  sha256:4f1c…  ▾            |
| | Cost        ~INR 0.60 · budget left after: INR 158.20          |       | "Dear Ms Kumar, …"                  |
| | Scope       These 3 exact messages, one time                   |       |                                     |
| | How to stop Use Pause/Stop above. Pause blocks new sends; it   |       |                                     |
| |             cannot undo accepted ones.                         |       |                                     |
| |---------------------------------------------------------------|       |                                     |
| | 🔒 Re-authentication required before your decision is sent    |       |                                     |
| | [ Approve once ]   [ Approve within scope… ]   [ Reject ]      |       |                                     |
| +---------------------------------------------------------------+       |                                     |
|-------------------------------------------------------------------------|                                     |
| [ Message Revenue OS…                                                ]  |                                     | R4
|                                                           [🎤]  [Send]  |                                     |
+--------------------------------------------------------------------------------------------------------------+

"Approve within scope…" only if offered by server; never for R3. Opens R7 modal:
  +------------------------------------------------------------+
  | Approve within this scope?                                 |
  | Audience: qualified accounts of goal "TN electronics…"     |
  | Channel: Email (sandbox) · Geography: Tamil Nadu, India    |
  | Rate: ≤ 10/day · Budget: ≤ INR 20.00 · Expires 20 Dec      |
  | Any change to recipients, content, policy or risk will     |
  | require a new approval.                                    |
  |                    [ Cancel ]  [ Approve this scope ]      |
  +------------------------------------------------------------+
Then step-up (OIDC re-auth) → POST decision → card shows server-confirmed result.
Stale card on second device → 409 → "Already approved by you on another device at 10:42".
```

## D4 — Policy-blocked explanation

```
+--------------------------------------------------------------------------------------------------------------+
| Revenue OS                                Acme Demo (tenant)                    ● Live   🔔 0   Priya ▾       | R1
|--------------------------------------------------------------------------------------------------------------|
| 1 goal · Running                                                   [ Pause this goal ▾ ]  [ Stop ]           | R2
|--------------------------------------------------------------------------------------------------------------|
|                      You · 11:05   Why did the agent not send to        | ACTIVE WORK                         |
|                                    Example Components Pvt Ltd?          | > TN electronics accounts           |
| +---------------------------------------------------------------+       |   Running · 1 action blocked        |
| | ⛔ BLOCKED BY POLICY                                           |       |                                     |
| | Action: Email to 1 recipient at Example Components Pvt Ltd     |       |                                     |
| | Reason: Recipient has opted out of contact (recorded 09 Dec).  |       |                                     |
| | Policy: policy@0.1.0                                           |       |                                     |
| | No approval can enable this action.                            |       |                                     |
| | What you can do: nothing is needed; the agent continues with   |       |                                     |
| | other accounts. To question the record, ask a Compliance       |       |                                     |
| | Officer.                                                       |       |                                     |
| | [Show evidence]                                                |       |                                     |
| +---------------------------------------------------------------+       |                                     |
|   (no Approve / Override / Try anyway controls exist on this card)      |                                     |
|-------------------------------------------------------------------------|                                     |
| [ Message Revenue OS…                                                ]  |                                     | R4
|                                                           [🎤]  [Send]  |                                     |
+--------------------------------------------------------------------------------------------------------------+
```

## D5 — Paused

```
+--------------------------------------------------------------------------------------------------------------+
| Revenue OS                                Acme Demo (tenant)                    ● Live   🔔 0   Priya ▾       | R1
|--------------------------------------------------------------------------------------------------------------|
| ⏸ Paused by you · 11:20 · 1 action still being confirmed                   [ Resume… ]  [ Stop… ]           | R2
|--------------------------------------------------------------------------------------------------------------|
| +---------------------------------------------------------------+       | ACTIVE WORK                         |
| | ⏸ GOAL PAUSED · TN electronics accounts                        |       | > TN electronics accounts           |
| | New sends are blocked.                                         |       |   Paused · 1 in flight              |
| | Still being confirmed with the provider (1):                   |       |                                     |
| |   • Email to 1 recipient — Outcome unknown — checking  [Details]|      |                                     |
| | Messages already accepted by the provider cannot be recalled.  |       |                                     |
| | [ Resume… ]   [ Stop goal… ]                                   |       |                                     |
| +---------------------------------------------------------------+       |                                     |
|                                                                         |                                     |
|   Resume… opens a confirmation dialog listing what restarts; step-up    |                                     |
|   if the server requires it. Stop… confirms that cancellation is final. |                                     |
|-------------------------------------------------------------------------|                                     |
| [ Message Revenue OS…                                                ]  |                                     | R4
|                                                           [🎤]  [Send]  |                                     |
+--------------------------------------------------------------------------------------------------------------+
```

## D6 — Offline

```
+--------------------------------------------------------------------------------------------------------------+
| Revenue OS                                Acme Demo (tenant)                    ○ Offline   🔔   Priya ▾      | R1
|--------------------------------------------------------------------------------------------------------------|
| Offline — Pause can't reach the server. Work continues on the server until you reconnect.  [Pause ⊘] [Stop ⊘]| R2
|--------------------------------------------------------------------------------------------------------------|
| ! You're offline. You can read this screen and write a draft. Nothing will be sent or approved until you're  |
|   back online.                                                                                               |
|--------------------------------------------------------------------------------------------------------------|
| +---------------------------------------------------------------+       | ACTIVE WORK                         |
| | APPROVAL REQUIRED · Risk R2 …                                  |       |   Status unavailable offline        |
| | Approvals need a live connection to verify you and the request.|       |   (last known 11:29, not live)      |
| | [ Approve once ⊘ ]  [ Approve within scope ⊘ ]  [ Reject ⊘ ]   |       |                                     |
| +---------------------------------------------------------------+       |                                     |
|                                  You · 11:31                            |                                     |
|                                  Also check Coimbatore suppliers        |                                     |
|                                  ⚠ Not sent — offline  [Retry] [Edit]   |                                     |
|-------------------------------------------------------------------------|                                     |
| [ Draft saved in this tab only                                       ]  |                                     | R4
|                                                          [🎤⊘]  [Send]  |                                     |
+--------------------------------------------------------------------------------------------------------------+
Cold start while offline: only the cached app shell + offline banner render; no conversation content from disk.
On reconnect: "Back online · syncing" → backfill → "Up to date". Unsent messages require Retry.
```
