# revenueos-contracts

Versioned, pure data contracts for Revenue OS (blueprint §9, §10, §15.2).
Pydantic v2 models + JSON Schema export. This package must never import
FastAPI, SQLAlchemy, Temporal, OpenAI or any I/O library (enforced by a test).

Human-facing documentation, the contract index and versioning rules live in
[`docs/contracts/README.md`](../../docs/contracts/README.md).

Version 0.6.0 applies the S04 rulings (`docs/decisions/S04-ratified.md`): the answers a model may give
and their readers (`agent_answers`), bounds (`agent_limits`), runs and activity types (`agent_runs`), prices
(`prices`), four system events, `goal.failed` from `running` and `blocked` (D-65), and resume from
`paused_budget` when budget is available (D-63). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.5.0 applies the S03 rulings (`docs/decisions/S03-ratified.md`): the system events
`goal.planning_started` and `goal.failed`, resume of a goal that was paused in `accepted` (D-55), and the
ID functions, payload types and names of the goal workflow (`workflow`; no Temporal import). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.4.0 applies the S02 rulings (`docs/decisions/S02-ratified.md`): goal commands
(`GoalCommandV1`, `decide_goal_command`), `version_conflict` and `invalid_transition` (409),
`COMMAND_CHECK_ORDER`, the events `goal.paused`, `goal.resumed` and `goal.cancelled`,
`parse_event_for_consumer`, `AuditRecordV1`, the event page with its opaque cursor, the goal id in
`request_fingerprint`, and the column names of migration 0003. Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.3.2 applies the fourth owner ruling set (`docs/decisions/S01-ratified.md` §8.5) and
reviewer findings SR-16/SR-17: `paused_budget` exits return a structured
`PausedBudgetExitDecision` (`decide_paused_budget_exit`; `allowed`, `reason`, `alert`); resume is
refused once the 7-day auto-cancel is due, judged on database time (keyword-only `db_now=`); an
invalid stored previous state refuses resume, still allows cancel and raises
`PausedBudgetAlert.INVALID_PREVIOUS_STATE`; elapsed-time and deadline checks compare in UTC; and a
pinned `tzdata` runtime dependency with `load_spend_window_zone` / `SpendWindowZoneError` (zones
are loaded only from the tzdata package, for the API's startup refusal). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.3.1 applies the third owner ruling set (`docs/decisions/S01-ratified.md` §8.4):
`method_not_allowed` (405, sent with `Allow`; Q-66 (ADR-Q7), replaces the interim `not_found`) and the
`route` / `method` steps at the head of `ERROR_CHECK_ORDER` (ADR question Q-96 (Q-14)); Q-86 (Q-12)
`paused_budget` exits (`resume_target`, `can_exit_paused_budget`, 7-day auto-cancel, no
auto-resume); Q-85 (Q-11) `remaining_budget_minor` / `reservation_allowed` (no clamping); Q-87 (Q-13) calendar
windows in `Asia/Kolkata` (`SPEND_WINDOW_TZ`, `window_reset_utc`, `retry_after_seconds`, using
stdlib `zoneinfo`; the runtime needs the IANA tz database). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.3.0 applies the later owner rulings (`docs/decisions/S01-ratified.md` §8, §8.2): the
contract-wide integer-only number rule in `parse_json_strict` (and float refusal in every hash
path), `spend_cap_reached` (429), `ERROR_CHECK_ORDER` (Q-71 (Q-9) precedence, amends D-04),
`GoalStatus.PAUSED_BUDGET` and the Q-70 (Q-8) spend-cap constants (enforced from S04). Changelog:
[`docs/contracts/README.md` §7](../../docs/contracts/README.md).

Version 0.2.0 applied the ratified pre-S01 amendments (`docs/decisions/S01-ratified.md` §6):
D-03 error codes, §9.3 event envelope + `OUTBOX_COLUMN_MAP`, RFC 8785 (JCS) canonicalization with
`parse_json_strict` and `request_fingerprint`, structured 202 `next`, the S01 allowlist and the
money rule, and `safe_validation_details` for 422 bodies. JCS is implemented in-package
(`jcs.py`, stdlib only). Runtime dependencies: the pinned `pydantic` and, from 0.3.2, the pinned
`tzdata` data package.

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
