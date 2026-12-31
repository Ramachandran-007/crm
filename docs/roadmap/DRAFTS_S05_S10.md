# Drafts for S05 to S10, last saved on 2026-12-31

**Status: DRAFT. Nothing here is in force, signed or built into the product.** These files are saved here so that the work is not lost. They move to their real places only after the human gate of the stage before.

- `s05/`: design of the research stage (v0.4.2), its decision record, one ADR, the data map, the question rows and a draft of the security test list, which its reviewer will issue once S04 is signed. The new database rights are a proposal.
- `s06/`: design of the web app, its decisions, and the independent review of v0.1. The review uses the question numbers of v0.1. The three `REVIEW_CODE_*` files are independent reviews of the web app's code. That code is not on GitHub: it waits for the S04 gate.
- `s07/`: design for sending messages (v0.2.3), its decisions and two independent reviews.
- `s08/`: design for replies and meetings (v0.2.3) and its decisions. Its reviews are in `s07/`, together with those of S07.
- `s09/`: design for sign-in and data protection (v0.4), its decisions, the review of v0.1, the common lock list of S04 to S09 (`LOCK_ORDER_S04_S09.md`) and `REVIEW3.md`, the last reading of S07, S08 and S09. Section 6 of it says yes to building S07, S08 and S09 once the stages before are signed, for S09 with conditions. When this was saved, nobody had yet checked the lines changed after that section. The sign-in standards have not been read either.
- `s10/`: first design for operations and cloud (v0.1) and its decisions. Its review has not finished, and its authors know of one error in section 6.3: an action that waited for approval at the time of a backup may have been sent afterwards. Nothing in it allows a cloud account or spending.

Each decision says who made it. Decisions made by the orchestrator are open to the owner's objection and are not the owner's own words. Several questions are left to the owner, a lawyer or an outside tester, and the designs name them.

Question numbers from Q-187 on are not registered on this branch.
