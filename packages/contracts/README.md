# revenueos-contracts

Versioned, pure data contracts for Revenue OS (blueprint §9, §10, §15.2).
Pydantic v2 models + JSON Schema export. This package must never import
FastAPI, SQLAlchemy, Temporal, OpenAI or any I/O library (enforced by a test).

Human-facing documentation, the contract index and versioning rules live in
[`docs/contracts/README.md`](../../docs/contracts/README.md).

Version 0.3.1 applies the third owner ruling set (`docs/decisions/S01-ratified.md` §8.4):
`method_not_allowed` (405, sent with `Allow`; ADR-Q7, replaces the interim `not_found`) and the
`route` / `method` steps at the head of `ERROR_CHECK_ORDER` (ADR question Q-14); Q-12
`paused_budget` exits (`resume_target`, `can_exit_paused_budget`, 7-day auto-cancel, no
auto-resume); Q-11 `remaining_budget_minor` / `reservation_allowed` (no clamping); Q-13 calendar
windows in `Asia/Kolkata` (`SPEND_WINDOW_TZ`, `window_reset_utc`, `retry_after_seconds`, using
stdlib `zoneinfo`; the runtime needs the IANA tz database). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.3.0 applies the later owner rulings (`docs/decisions/S01-ratified.md` §8, §8.2): the
contract-wide integer-only number rule in `parse_json_strict` (and float refusal in every hash
path), `spend_cap_reached` (429), `ERROR_CHECK_ORDER` (Q-9 precedence, amends D-04),
`GoalStatus.PAUSED_BUDGET` and the Q-8 spend-cap constants (enforced from S04). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.2.0 applied the ratified pre-S01 amendments (`docs/decisions/S01-ratified.md` §6):
D-03 error codes, §9.3 event envelope + `OUTBOX_COLUMN_MAP`, RFC 8785 (JCS) canonicalization with
`parse_json_strict` and `request_fingerprint`, structured 202 `next`, the S01 allowlist and the
money rule, and `safe_validation_details` for 422 bodies. JCS is implemented in-package
(`jcs.py`, stdlib only), so the package has no runtime dependency beyond the pinned `pydantic`.

```bash
cd packages/contracts
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest -q
.venv/bin/python scripts/export_schemas.py          # writes docs/contracts/schemas/*.json
.venv/bin/python scripts/export_schemas.py --check  # CI drift check (exit 1 on drift)
uvx ruff@latest check src tests scripts
uvx --with pydantic==2.14.4 mypy --strict src
```

JCS golden vectors live in `tests/vectors/` as exact bytes. Their expected outputs were
cross-checked against a Node.js reference (`JSON.stringify` + UTF-16 key sort) and `sha256sum`.
