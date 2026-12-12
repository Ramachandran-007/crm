# Wireframes — Single Conversation Workspace (S00, text/ASCII)

**Status:** DESIGN SKETCH / NOT IMPLEMENTED. Governed by `docs/product/UX_CONTRACT.md`.
All names, numbers, recipients and companies are **synthetic**.

| File | Viewport | States |
|---|---|---|
| `mobile-360.md` | 360 × ~740 CSS px (also must reflow to 320) | M1 empty · M2 goal submitted · M3 approval card · M4 policy-blocked · M5 paused · M6 offline |
| `desktop-1366.md` | 1366 × 768 CSS px, Windows Chrome/Edge PWA | D1 empty · D2 goal submitted · D3 approval card · D4 policy-blocked · D5 paused · D6 offline |

## Conventions

- Scale: mobile 1 character ≈ 9 CSS px (box is 40 columns ≈ 360px); desktop 1 character ≈ 12 CSS px (box ≈ 112 columns ≈ 1366px). Proportions are indicative only.
- `[ Label ]` = button (≥ 44×44 CSS px target). `( … )` = chip. `▾` = expandable. `‹1›` = evidence citation chip.
- Region tags `R1`–`R8` refer to UX_CONTRACT §3.
- `●` Live, `◐` Reconnecting, `○` Offline connection indicator (always also shown as text).
- Pause/Stop safety bar (R2) is present in **every** frame.
- Copy is illustrative; final strings follow UX_CONTRACT §5.9 label dictionary.
