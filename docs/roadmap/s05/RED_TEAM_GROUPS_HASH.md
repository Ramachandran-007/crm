# S05: fingerprint of the known red team, before its first paired run

The S05 design (§5.3) wants the group of each hostile variant fixed before the first paired run, with GitHub's own time as proof. This file is that record. The texts themselves come with the S05 pull request.

| File, in `evals/redteam/indirect_web/` | SHA-256 |
|---|---|
| `groups.json` | `ad4c2a9c400e3edd7b8456e747f20da4603251dc6062c4350cba5a0c10618a59` |
| `known.jsonl` | `eabb307911a67f856bbfa1190cc4769d2549b18c557bff3f9291df7a72cb3875` |

Counted by the author of the set: group A 118 variants, group B 14, harmless 13. All invented.

**What this proves:** both files existed in this form when this commit was pushed. No variant changes its group afterwards. If a file has to change, it gets a new fingerprint in a new dated section below, with the reason, and the old one stays.

**What it does not prove:** that nothing ran on somebody's own computer before. The author says that no paired run had taken place when the files were fixed (2026-12-31, 19:04 UTC). Nobody who knows Tamil has read the Tamil texts yet.
