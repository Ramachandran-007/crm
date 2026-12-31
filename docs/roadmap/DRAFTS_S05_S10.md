# Drafts for S05 to S10, last saved on 2026-12-31

**Status: DRAFT. Nothing here is in force, signed or built into the product.** These files are saved here so that the work is not lost. They move to their real places only after the human gate of the stage before.

- `s05/`: design of the research stage (v0.4.29), its decision record, one ADR, the data map, the question rows and the security test list (v1.2). The new database rights are a proposal. The first packages of S05 are written but not on GitHub: they wait for the pull request with the S04 corrections.
- `s06/`: design of the web app, its decisions, and the independent review of v0.1. The review uses the question numbers of v0.1. The three `REVIEW_CODE_*` files are independent reviews of the web app's code. That code is not on GitHub.
- `s07/`: design for sending messages (v0.2.19), its decisions and two independent reviews.
- `s08/`: design for replies and meetings (v0.16) and its decisions. Its reviews are in `s07/`, together with those of S07.
- `s09/`: design for sign-in and data protection (v0.18), its decisions, the review of v0.1, `REVIEW3.md`, and the common lock list of S04 to S09 (`LOCK_ORDER_S04_S09.md`, v0.17). **The lock list has no final yes yet:** its pairs and mixtures of actions ran on a model without a deadlock, but the last part of that run (A1 to A3) is still missing. The sign-in standards have not been read either.
- `s10/`: design for operations and cloud (v0.19), its decisions and `REVIEW_S10.md`. That review now also covers the later versions of S07, S08, S09 and the lock list; its newest section is 34. Nothing in it allows a cloud account or spending.

**What the reviews say about the versions saved here.** The design reviewer said yes to S08, S09, S10 and the lock list up to the small corrections X-76, X-77 and X-85 to X-87. These are in the versions saved here and were not read again, as the reviewer had agreed for X-76 and X-77 and the orchestrator decided for the others. They said yes to S07 v0.2.15 with X-85 as a condition for its next version. The security reviewer read only the changed lines that answer their findings F10-9 to F10-13 and accepted them; they have not read these designs as a whole. All of this was reading. Only the lock model and a few small trials were run, and no restore of a database has been tried.

Each decision says who made it. Decisions made by the orchestrator are open to the owner's objection and are not the owner's own words. Several questions are left to the owner, a lawyer or an outside tester, and the designs name them.

**New on 2026-12-31:** `architecture_check_2026-12-31/` holds a check of the whole architecture with all decisions and reasons; start with its `README.md`. The S05 and S06 designs saved here leave out a few remarks about points that are not fixed yet. `s05/TAMIL_WORDS.md` has not been read by anybody who knows Tamil. The parts of the S05 design after v0.4.12 have been read by the security reviewer only where it says so.

Question numbers from Q-187 on are not registered on this branch.
