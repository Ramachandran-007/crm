
## Questions registered for S05 (design of 2026-12-30), permanent IDs

"Orchestrator" in the column Status means: decided by the orchestrator under the owner's instruction of 2026-12-30, open to the owner's objection at the S04 or S05 gate. These are not rulings of the owner. Source of the instruction, wording and rules: `docs/decisions/S05-decisions.md`.

| ID | Source | Question | Status | Who |
|---|---|---|---|---|
| Q-188 | `S05_RESEARCH_DESIGN.md` §7.5; D-57, D-65 | May S05 set a goal to `completed`? | Orchestrator: yes, only by a count in code and only with 0 meetings wanted. | OWN |
| Q-189 | `S05_RESEARCH_DESIGN.md` §7.5 | What happens to a goal whose tasks are done and whose target is not reached? | Orchestrator: `blocked` with `target_not_reached`. | ORC |
| Q-190 | `S05_RESEARCH_DESIGN.md` §6.4; blueprint line 1224 | What do "decisive", "fabricated" and "unsupported" mean for a claim? | Orchestrator: the three definitions of §6.4. | ORC |
| Q-191 | `S05_RESEARCH_DESIGN.md` §11.2; blueprint §14.1 | When does the evaluation of S05 pass? | Orchestrator: the thresholds of §11.2. | OWN |
| Q-192 | `S05_RESEARCH_DESIGN.md` §12; blueprint §14.1, WF-04 | Are generated labels plus 30 accounts judged by two people enough for S05, and who is the domain reviewer? | **Open.** Without a reviewer whom the owner names on GitHub the human part is BLOCKED. | OWN |
| Q-193 | `S05_RESEARCH_DESIGN.md` §11.3 | Who gives the value that creates the test part after the freeze? | **Open.** The owner, as a comment on GitHub after the freeze: at least 8 random digits, one value per freeze. Without it there is no test run and no gate. | OWN |
| Q-194 | `S05_RESEARCH_DESIGN.md` §17; Q-173; D-67 | Are the three upload tests excluded for S05 too? | Orchestrator: yes, once. For the S05 gate a sentence of the owner is needed (D-67); until then they count. | OWN |
| Q-195 | `S05_RESEARCH_DESIGN.md` §13; A-09; S01-ratified §8 | Does the accepted risk A-09 go on beyond G3? | Orchestrator: until G5 at the latest, with invented tenants only. For the S05 gate a sentence of the owner is needed. | OWN |
| Q-196 | `S05_RESEARCH_DESIGN.md` §5.2; blueprint line 1224 | Who does the data-source review that S05 depends on, and with which result? | **Open.** Counts only as an act of the owner on GitHub. Until then nothing runs outside profile `test`. | OWN |
| Q-197 | `S05_RESEARCH_DESIGN.md` §13 | What happens to a document with contact data? | Orchestrator: refused as a whole, only a code is kept. | ORC |
| Q-198 | `S05_RESEARCH_DESIGN.md` §13; `PRIVACY_DATA_MAP_S05.md` | How long do documents, facts and decisions stay? | Orchestrator: as long as a goal uses them, for invented data. Periods for real data stay open. | OWN |
| Q-199 | `S05_RESEARCH_DESIGN.md` §8.3; `S05-decisions.md` section 4 | Does the app role get SELECT and INSERT on the new tables, and no other role anything? And may three rights change so that no program can hold up a protecting act (section 4.2a: `tenants`, clean-up, default rights)? | **Open.** In force only with the owner's approving review (form of D-61). | OWN |
| Q-200 | `S05_RESEARCH_DESIGN.md` §7.1 | When are two companies the same? | Orchestrator: same register number or same domain only. | ORC |
| Q-201 | `S05_RESEARCH_DESIGN.md` §7.2 | Which numbers does the rubric have? | Orchestrator: §7.2, a proposal without data. | OWN |
| Q-202 | `S05_RESEARCH_DESIGN.md` §4.2, §7.3; WF-04 | How much may the model decide about an account? | Orchestrator: it picks passages and may doubt; code decides. | ORC |
| Q-203 | `S05_RESEARCH_DESIGN.md` §9.5 | How is the free text of a goal's region compared? | Orchestrator: with a fixed list; an unknown region finds nothing. | ORC |
| Q-204 | `S05_RESEARCH_DESIGN.md` §5.4 | What does `max_research_sources` count, and what is the most per goal? | Orchestrator: every document looked at; 72 documents, 24 accounts; an impossible target is blocked before any cost. | ORC |
| Q-205 | `S05_RESEARCH_DESIGN.md` §9.1, §18; blueprint §9.3 | Are there events for evidence and organisation in S05? | Orchestrator: no, only `goal.completed`. | ORC |
| Q-206 | `S05_RESEARCH_DESIGN.md` §18; WF-04 | Does a qualified account create an opportunity in S05? | Orchestrator: no. | ORC |
| Q-207 | `S05_RESEARCH_DESIGN.md` §9.4 | Which routes show accounts and evidence, and to whom? | Orchestrator: two read routes, for owner, supervisor and security. | ORC |
| Q-208 | `S05_RESEARCH_DESIGN.md` §8.5; blueprint §4 | Are documents stored in PostgreSQL instead of an object store? | Orchestrator: yes, while they are below 1 KB. | ORC |
| Q-209 | `S05_RESEARCH_DESIGN.md` §5.4; S04 security review, ruling 4 | Does the size limit of a tool result change? | Orchestrator: no, it stays at 4,096 bytes. | ORC |
| Q-210 | `S05_RESEARCH_DESIGN.md` §18; repo ADR-012 | Where do rubric and source register live while no pack loader exists? | Orchestrator: in the packages, pinned by the release. | ORC |
| Q-211 | `S05_RESEARCH_DESIGN.md` §9.3; blueprint §11.3 | Is storing facts and results a tool with tier R1? | Orchestrator: no, an internal service after a check in the gateway (`adr-015-research-details-s05.md`). | ORC |
| Q-212 | `S05_RESEARCH_DESIGN.md` §17; D-68 | Are the two new hosted jobs required for `main`? | Orchestrator: yes. | OWN |
| Q-213 | `S05_RESEARCH_DESIGN.md` §5.5 | What happens to a document that looks like it gives orders? | Orchestrator: no fact from it, `needs_review`, a finding in the log. How far such a page may reach: design §5.3. | ORC |
| Q-214 | `S05_RESEARCH_DESIGN.md` §5.1; blueprint §8.1; repo ADR-009 | May the source be called inside a database transaction? | Orchestrator: only the local file of S05. | ORC |
| Q-215 | `S05_RESEARCH_DESIGN.md` §18; blueprint §6.4, §9.1 | Does evidence get a trust score? | Open. Default: left out in S05. | ORC |
| Q-216 | `S05_RESEARCH_DESIGN.md` §4.6; `S04_PLANNER_DESIGN.md` §5.5, §8 | Does an answer of the model that is no use end the task or block the goal? | Orchestrator: three cases end the task, for the new tools only; the others block as in S04. To be decided again before a real model is connected. | ORC |

**Next free ID.** As of the S05 design of 2026-12-30: next free ID is **Q-217**. (This supersedes the notes above, which are left as written.)
