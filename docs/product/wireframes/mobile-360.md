# Mobile wireframes — 360 CSS px (Android Chrome / iOS Safari)

**Status:** DESIGN SKETCH / NOT IMPLEMENTED. See `../UX_CONTRACT.md`. Synthetic data only.

Focus order in every frame: skip link → R1 → **R2 Pause/Stop** → R5 → R3 (latest) → R4.

---

## M1 — Empty state

```
+--------------------------------------+
| Revenue OS   Acme Demo   ● Live  🔔0 ☰| R1
|--------------------------------------|
| Nothing running      [Pause] [Stop]  | R2 (disabled: "Nothing running")
|--------------------------------------|
|                                      |
|  Tell me what you want to achieve.   | R3
|  I'll plan it, show you evidence,    |
|  and ask before anything leaves      |
|  your organisation.                  |
|                                      |
|  Outbound contact is OFF unless your |
|  organisation approves it.           |
|                                      |
|  Try:                                |
|  ( Find 30 qualified accounts in    )|  <- fills composer,
|  (  Tamil Nadu electronics mfg.     )|     never auto-sends
|  ( What are my agents doing now?    )|
|  ( What did you spend yesterday?    )|
|                                      |
|--------------------------------------|
| [ Message Revenue OS...          ]   | R4
|                          [🎤] [Send] | (🎤 hidden if voice flag off)
+--------------------------------------+
```

## M2 — Goal submitted (confirmation → accepted → progress)

```
+--------------------------------------+
| Revenue OS   Acme Demo   ● Live  🔔0 ☰| R1
|--------------------------------------|
| 1 goal · Running     [Pause] [Stop]  | R2
| ( TN electronics accounts · Running ) | R5 chips ▾
|--------------------------------------|
|                     You · 10:02  Sent|
|   Find 30 qualified electronics      |
|   manufacturers in Tamil Nadu and    |
|   prepare an engagement plan. Don't  |
|   contact anyone yet.                |
|                                      |
| Revenue OS agent · 10:02             |
| +----------------------------------+ |
| | CONFIRM GOAL                     | | task card,
| | Research accounts                | | goal-confirmation
| | Target: Electronics mfg,         | | variant (§5.3)
| |   Tamil Nadu, India              | |
| | Success: 30 qualified accounts   | |
| | Budget limit: INR 200.00         | |
| | Deadline: 31 Dec 2026            | |
| | Outbound contact: OFF            | |
| | [Confirm goal] [Change request]  | |
| | [Cancel]                         | |
| +----------------------------------+ |
|                     You · 10:03      |
|              Confirmed goal          |
| +----------------------------------+ |
| | GOAL · Accepted → Running        | |
| | 12 of 30 accounts researched     | | progress card,
| | 4 need review                    | | updated in place
| | Spent INR 41.20 of 200.00        | |
| | Updates live · 10:14             | |
| | [Show evidence] [Pause this goal]| |
| +----------------------------------+ |
|--------------------------------------|
| [ Message Revenue OS...          ]   | R4
|                          [🎤] [Send] |
+--------------------------------------+
```

## M3 — Approval card (R2 external bounded, step-up required)

```
+--------------------------------------+
| Revenue OS   Acme Demo   ● Live  🔔1 ☰| R1
|--------------------------------------|
| 1 goal · Waiting for approval        | R2
|                      [Pause] [Stop]  |
|--------------------------------------|
| +----------------------------------+ |
| | APPROVAL REQUIRED      R2 ⚠ text | |
| | Expires 18:00 today (in 7h 12m)  | |
| |----------------------------------| |
| | WHAT                             | |
| | Send 3 drafted emails (sandbox)  | |
| | "Authorize only these exact      | |
| |  drafts to these verified        | |
| |  recipients"                     | |
| | WHY                              | |
| | Accounts scored qualified for    | |
| | goal "TN electronics accounts"   | |
| | EVIDENCE  ‹1› ‹2› ‹3›            | |
| | IMPACT                           | |
| | R2 external, bounded. Emails     | |
| | cannot be recalled once accepted | |
| | by the provider.                 | |
| | RECIPIENTS / CHANNEL             | |
| | 3 recipients · Email   ▾ list    | |
| | Drafts ▾ (sha256:4f1c…, 9a0e…,   | |
| |   c771…)                         | |
| | COST                             | |
| | ~INR 0.60 · leaves INR 158.20    | |
| | SCOPE                            | |
| | These 3 messages, once.          | |
| | Policy policy@0.1.0              | |
| | HOW TO STOP                      | |
| | Use Pause/Stop at the top. Pause | |
| | blocks new sends; it can't undo  | |
| | accepted ones.                   | |
| |----------------------------------| |
| | 🔒 Re-authentication required    | |
| | [      Approve once            ] | | full-width,
| | [   Approve within scope       ] | | ≥44px, stacked
| | [          Reject              ] | | for one-hand use
| +----------------------------------+ |
|--------------------------------------|
| [ Message Revenue OS...          ]   | R4
|                          [🎤] [Send] |
+--------------------------------------+

"Approve within scope" appears ONLY if the server offers it, never for R3.
Tap → R7 dialog listing audience, channel, geography, schedule, rate,
budget, expiry → [Approve this scope] [Cancel].
Typing or saying "yes" here does NOT approve.

After server confirmation the button block is replaced by:
| | ✓ Approved once by you · 10:42   | |
| |   Policy policy@0.1.0            | |
```

## M4 — Policy-blocked explanation

```
+--------------------------------------+
| Revenue OS   Acme Demo   ● Live  🔔0 ☰| R1
|--------------------------------------|
| 1 goal · Running     [Pause] [Stop]  | R2
|--------------------------------------|
|                     You · 11:05      |
|   Why did the agent not send to      |
|   Example Components Pvt Ltd?        |
|                                      |
| +----------------------------------+ |
| | ⛔ BLOCKED BY POLICY              | |
| | Email to 1 recipient at          | |
| | Example Components Pvt Ltd       | |
| |                                  | |
| | Reason: Recipient has opted out  | |
| | of contact (recorded 09 Dec).    | |
| | Policy policy@0.1.0              | |
| |                                  | |
| | No approval can enable this      | |
| | action.                          | |
| |                                  | |
| | What you can do: nothing is      | |
| | needed. The agent will continue  | |
| | with other accounts.             | |
| | [Show evidence]                  | |
| +----------------------------------+ |
|  (no Approve / Override / Retry)     |
|--------------------------------------|
| [ Message Revenue OS...          ]   | R4
|                          [🎤] [Send] |
+--------------------------------------+
```

## M5 — Paused (with in-flight disclosure)

```
+--------------------------------------+
| Revenue OS   Acme Demo   ● Live  🔔0 ☰| R1
|--------------------------------------|
| ⏸ Paused · 1 action in flight        | R2
|                     [Resume] [Stop]  | (Resume → confirm dialog)
|--------------------------------------|
| +----------------------------------+ |
| | ⏸ GOAL PAUSED                    | |
| | TN electronics accounts          | |
| | Paused by you · 11:20            | |
| |                                  | |
| | New sends are blocked.           | |
| | Still being confirmed with the   | |
| | provider (1):                    | |
| |  • Email to 1 recipient —        | |
| |    Outcome unknown — checking    | |
| | Messages already accepted by the | |
| | provider cannot be recalled.     | |
| |                                  | |
| | [Resume…]  [Stop goal…]          | |
| +----------------------------------+ |
|                                      |
| Before server confirms, R2 reads:    |
| "Pause requested…" (never "Paused")  |
|--------------------------------------|
| [ Message Revenue OS...          ]   | R4
|                          [🎤] [Send] |
+--------------------------------------+
```

## M6 — Offline (airplane mode)

```
+--------------------------------------+
| Revenue OS   Acme Demo  ○ Offline 🔔 ☰| R1
|--------------------------------------|
| Offline — Pause can't reach the      | R2 (controls disabled,
| server. Work continues on the server.|  explanation visible)
|              [Pause ⊘] [Stop ⊘]      |
|--------------------------------------|
| ! You're offline. You can read this  | banner
|   screen and write a draft. Nothing  |
|   will be sent or approved until     |
|   you're back online.                |
|--------------------------------------|
| (in-memory items from this session   | R3 — nothing loaded
|  only; after a cold start this area  |  from device storage
|  shows only the banner)              |
|                                      |
| +----------------------------------+ |
| | APPROVAL REQUIRED (R2)           | |
| | …                                | |
| | Approvals need a live connection | |
| | to verify you and the request.   | |
| | [Approve once ⊘] [Reject ⊘]      | |
| +----------------------------------+ |
|                     You · 11:31      |
|   Also check Coimbatore suppliers    |
|   ⚠ Not sent — offline  [Retry][Edit]|
|--------------------------------------|
| [ Draft saved in this tab only    ]  | R4
|                          [🎤⊘][Send] |
+--------------------------------------+

On reconnect: banner → "Back online · syncing" → "Up to date".
Unsent message stays "Not sent" until the user presses Retry.
```

## Mic permission denied (supplementary, R4 detail)

```
|--------------------------------------|
| [ Message Revenue OS...          ]   |
|          [🎤̸ Microphone blocked][Send]|
+--------------------------------------+
Tap → dialog: "Microphone access is blocked for this site.
To use voice: <browser-specific steps>. You can keep typing —
everything works without voice."  [Keep typing]
```
