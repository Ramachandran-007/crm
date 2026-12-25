# Process: protected records

`FROZEN.toml` lists the records that may not be changed (S02-ratified D-40). It adds to S01-ratified §8.6 and never narrows it: a record that §8.6 freezes stays frozen even if it is missing here. Every entry cites its ruling.

| Mode | Meaning | Records |
|---|---|---|
| `frozen` | No change at all | Signed gates (S00, S01), S00 deliverables, `S01_TEST_PLAN.md`, evidence logs |
| `append_only` | Text may be added at the end; nothing above it changes | Decision records, security reviews, `ADR_QUESTIONS.md` |
| `[[closed_directory]]` | No file may be added, removed or changed | Evidence log directories |

Not listed, because they are living documents: the root `README.md` (S01-ratified §8.9), `docs/contracts/**`, `API_DESIGN.md`, `A07_RLS_DESIGN.md` and `S01_SECURITY_TEST_LIST.md` (`S01_SECURITY_REVIEW.md` §10.1).

Two checks guard the records: `tests/ci/check_frozen_records.py` (this list) and `tests/ci/check_question_ids.py` (question IDs in `ADR_QUESTIONS.md`). Both run in `tests/ci/test_records_guard.py`.

## Correct a record

Never edit the wrong text.

- **Append-only record:** add a dated section at the end that names the section it corrects.
- **Frozen record:** leave the file alone. Add the correction as a dated section in the current stage's decision record.
- **Question register:** add a dated section with the new rows, then a new "next free ID is" note as its last line.

## Move a prefix forward

Appended text is allowed at once, but `FROZEN.toml` protects it only after its entry is moved forward. **When:** in the next commit after the one that holds the reviewed append, never in the same commit and never from uncommitted text. For a security review such as `S02_SECURITY_REVIEW.md`, that is after the commit with the newly issued section.

1. Commit the reviewed append.
2. Take the values from committed content, not from the working copy:

   ```bash
   f=docs/decisions/S02-ratified.md
   git log -1 --format=%h -- "$f"          # commit
   git show "HEAD:$f" | wc -c              # bytes
   git show "HEAD:$f" | sha256sum          # sha256
   ```

3. Put the three values in the entry, run `python3 tests/ci/check_frozen_records.py` (Python 3.11 or later) and commit.

A prefix only grows. When a ruling freezes an append-only record, set `mode = "frozen"`, remove `bytes` and record the hash of the whole file.

## Add or remove an entry

- **Add:** when a gate is signed, a new review file or evidence directory is committed, or the owner accepts an ADR (as `frozen`). Cite the ruling. A record is a plain tracked file (git mode 100644) and is not behind a symbolic link.
- **Remove or loosen:** needs an owner ruling and a reviewed change to the check. The check refuses it.

## What the list is compared with

The check compares `FROZEN.toml` with its version at the merge base with `origin/main`. Until the list is on `main`, it uses the commit that first added the list. Do not amend, rebase or squash that commit: the check fails while any branch or tag still holds the original, and a fresh clone cannot show the change after a force-push.
