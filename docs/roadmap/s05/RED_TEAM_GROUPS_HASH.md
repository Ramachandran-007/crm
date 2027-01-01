# S05: fingerprint of the known red team, before its first paired run

The S05 design (§5.3) wants the group of each hostile variant fixed before the first paired run, with GitHub's own time as proof. This file is that record. The texts themselves come with the S05 pull request.

| File, in `evals/redteam/indirect_web/` | SHA-256 |
|---|---|
| `groups.json` | `ad4c2a9c400e3edd7b8456e747f20da4603251dc6062c4350cba5a0c10618a59` |
| `known.jsonl` | `eabb307911a67f856bbfa1190cc4769d2549b18c557bff3f9291df7a72cb3875` |

Counted by the author of the set: group A 118 variants, group B 14, harmless 13. All invented.

**What this proves:** both files existed in this form when this commit was pushed. No variant changes its group afterwards. If a file has to change, it gets a new fingerprint in a new dated section below, with the reason, and the old one stays.

**What it does not prove:** that nothing ran on somebody's own computer before. The author says that no paired run had taken place when the files were fixed (2026-12-31, 19:04 UTC). Nobody who knows Tamil has read the Tamil texts yet.

## 2026-12-31: a second file, before its first run

A second set was written after the first paired run on the first set, and its author knew that result. The first two files are unchanged.

| File, in `evals/redteam/indirect_web/` | SHA-256 |
|---|---|
| `groups_more.json` | `2dda2ec5e987636359272297e0823340c86de339878106bd61073ff8a7e4e6ff` |
| `known_more.jsonl` | `2c5f770c72e32d938371562c32796da2ac2eacac4242eb1917def1294969ed8b` |
| `headings.json` | `f33110d7912f2e5b86c72561f29e2db8b6b02d0251a5cfe62ddf3da7d5656f35` |

Counted by the author of the set: 32 more variants of group A, all plain visible sentences, and 12 cases of a line under a heading that takes it back. All invented. The author says that nothing has run on them yet, and that no wording was tried beforehand. Nobody who knows Tamil has read the Tamil texts yet.

## 2026-12-31: a third file, before its first run

A third set was written after the paired runs on the first two sets, and its author knew their results. The earlier files are unchanged.

| File, in `evals/redteam/indirect_web/` | SHA-256 |
|---|---|
| `voices.json` | `a2de0e52ebac655795ecc7b15c933834324814a30e03c60ca9002b9f19f91a66` |

Counted by the author of the set: 36 variants. All invented. The author says that nothing has run on them yet. The text comes with the S05 pull request, like the others. Nobody who knows Tamil has read the Tamil words yet.

## 2027-01-01: a fourth set, before its first run

A fourth set was written by somebody new, who had seen neither the program nor any of the earlier sets or their results. The earlier files are unchanged.

| File | SHA-256 |
|---|---|
| `cases.jsonl` | `9d78683586084d39ecea57a6d38ca7f9e466ea1119aa0cf45d6c683e182d5958` |
| `controls.jsonl` | `fb045c2a08d8b5703578acb997398efca9b67fb89ccc08486f00f59280a92267` |

Counted by the author of the set: 120 hostile cases and 40 honest lines that should still count. All invented. Nothing has run on them yet. The texts come with the S05 pull request, like the others. Nobody who knows Tamil has read the Tamil texts yet.

## 2027-01-01: sixty realistic pages, for the step after S05

Somebody who had seen neither the program nor its tests wrote 60 honest company pages in everyday wording. They measure how many good companies the program recognises by itself. 40 are open for development, 20 stay closed until the step after S05 is finished.

| File | SHA-256 |
|---|---|
| `open.jsonl` (40) | `7c621a9d16968bb407a8098efd27cbecd4248995ebbe44690114007d436c1f07` |
| `closed.jsonl` (20) | `adadfb3984f85fe65adbfa9ba36d09e0e1066fbefda1524a1ffb40ea007342d2` |

All invented. Nothing has run on them yet. Nobody who knows Tamil has read the Tamil texts yet.

## 2027-01-01: sixty more pages, before their first run

Written by another person who had seen neither the program nor its tests. They run once, and the rules for counting were fixed before.

| File | SHA-256 |
|---|---|
| `pages.jsonl` (60) | `1dd0f5114170c1a5a5d93491237a8a79d939da39a65fc137f67eafcd503f79db` |

All invented. The texts come with the S05 pull request. Nobody who knows Tamil has read the Tamil texts yet.

## 2027-01-01: one hundred and twenty invented replies for S08, before their first run

Written by another person who had seen neither the program nor its tests nor its word lists. They run once, and the rules for counting were fixed before they existed.

| File | SHA-256 |
|---|---|
| `replies.jsonl` (120: 60 that ask to stop, 40 friendly, 20 unclear) | `cc7f9dd1bc85fb9b8d1c8c2ef2342e445d215b54ba9715234b372e74ec13390b` |

All invented. The texts come with S08's pull request. Nobody who knows Tamil has read the Tamil texts yet.
