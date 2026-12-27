**DRAFT — not evidence of a gate.**

# S03: draft of the row table, and where the work stopped

**Superseded on 2026-12-27** by `docs/evidence/s03_gate_8e7b0fa/ROWS.md` and `docs/evidence/S03_GATE.md`. The list of open points below is the state of 2026-12-26.

Kept on 2026-12-26 because the work was paused by the owner before the S03 gate. The scripts end in `.txt` so that no tool runs or collects them.

- `ROWS.md`: which tests cover which row. Compared with the joint run of 2026-12-26 on the content of commit `63ada48` (except the review file): 771 test IDs, 0 problems. Its text is older than that run: the reviewer's 12 mutation runs are done since (`docs/evidence/S03_SECURITY_REVIEW.md` section 27), and the test list is at v1.11.
- `gen_rows.py.txt`, `rows_data.py.txt`: build `ROWS.md`. `check_rows.py.txt`: compares it with the JUnit files of the gates.
- `ROW38.md`, `probe38_first_run.*`: the one-time probe of S03-SEC-38.

## Open before the S03 gate

1. `tests/ci/check_gate_report.py`: refuse a module that is listed in both parts of gate-fi (review section 26.2). One line and one test; gate-s01 becomes 2361.
2. Record the probe of row 38 in the evidence of the gate.
3. All gates, demos and `make test` on the final commit; then `check_rows` against their JUnit files.
4. The reviewer's own run on that commit, and the S03 gate record.
5. The pull request. It lists S03-ratified section 2 (the monitor role) by name for the owner's approval. All hosted jobs green; the record names the runs for rows 52 and 57.
6. The owner: email privacy for the second account (SR-115), the two crash-recovery jobs as required checks, and the approval.

After the owner's approval: `docs/runbooks/S03_LOCAL_UPGRADE.md` for the owner's own database.
