# Revenue OS: S06 decisions (draft v0.2)

Belongs to `S06_PWA_DESIGN.md` v0.2 (§ numbers refer to it). v0.1 stands beside this file. All IDs from Q-217 to Q-240 are **proposed** and not registered.

**On the numbers:** Q-187 belongs to S04, Q-188 to Q-216 to S05. S06 starts at Q-217, without gaps. Every number of v0.1 moved up by two:

| v0.1 | v0.2 | About | | v0.1 | v0.2 | About |
|---|---|---|---|---|---|---|
| Q-215 | **Q-217** | Who reads the sentence | | Q-226 | **Q-228** | Polling |
| Q-216 | **Q-218** | Cost of reading chat | | Q-227 | **Q-229** | Read routes |
| Q-217 | **Q-219** | Costs on the screen | | Q-228 | **Q-230** | Rules of a proposal |
| Q-218 | **Q-220** | Local sign-in | | Q-229 | **Q-231** | Where the session lives |
| Q-219 | **Q-221** | Real phones | | Q-230 | **Q-232** | Pages for goals, plan, costs |
| Q-220 | **Q-222** | Approvals | | Q-231 | **Q-233** | Blocked goal |
| Q-221 | **Q-223** | Voice | | Q-232 | **Q-234** | Monitor findings |
| Q-222 | **Q-224** | Upload-size tests | | Q-233 | **Q-235** | Packages |
| Q-223 | **Q-225** | Database rights | | Q-234 | **Q-236** | Repeat key for voice |
| Q-224 | **Q-226** | Required jobs | | Q-235 | **Q-237** | Order of S05 and S06 |
| Q-225 | **Q-227** | People and devices | | new | **Q-238, Q-239, Q-240** | Two halves; answer envelope; questions to the agents |

`REVIEW.md` uses the numbers of v0.1.

## Who decided what

- **[O]** means: *decided by the orchestrator under the owner's instruction of 2026-12-30, open to the owner's objection at the S04 or S06a gate (S06b rows: at the S06b gate).* These are not the owner's own words. I know the instruction only from the orchestrator's message; when the rows are registered, its text or place should be named.
- **[OPEN]** means: not decided. It needs a person or the owner's review.
- An **[O]** row replaces no gate. S06a code is merged only after the signed S04 gate, S06b code only after S05 and S06a.
- "If the owner objects" is the safest state. It opens nothing.

## A. Open: a person is needed

| ID | Question | Recommended | What it means for you |
|---|---|---|---|
| **Q-225 [OPEN]** | New rights in the database (§5, S06b only) | API role: four new tables. Agent role: only the messages it is reading. Clean-up role: may delete old chats | No process can read or delete more of the chat than its task needs |
| **Q-227 [OPEN]** | Who tests with real devices and screen readers, on which devices? | Name two people, one of them used to a screen reader; one Windows computer, one Android phone, one iPhone | Machines cannot replace this. Please look for the people now |
| **Q-221 [OPEN]** | May a real phone reach the test app? Our rule allows only this computer | Android over a USB cable: yes. iPhone: one supervised hour with a **separate throwaway program that is never merged**, or wait for a protected test system | Without your exception nobody can say that the app works on a phone |
| **Q-105 [OPEN]** (registered; also legal) | How long may chats with **real** data stay, and which legal texts belong to chat and voice? | Lawyer and owner. Until then invented data only, 30 days as a placeholder | No real person's words may go into this system yet |

**What can be built without them, and where work stops:**

| ID | Can be built | Work stops at |
|---|---|---|
| Q-225 | **All of S06a**, which needs no new right. Of S06b: migration 0007 and all code on top of it, on a branch and on throwaway databases | **The merge of C9**, and with it C10b and C11, and any upgrade of a database that is kept. In force only with your approving review of the pull request that carries the dated section (form of D-61) |
| Q-227 | All code of both halves, all automatic tests, the forms and instructions for the testers | **The human rows of the S06a gate**, and again of S06b. They are BLOCKED, never passed. No agent fills in a device record |
| Q-221 | All code of both halves; simulated small screens; a real Windows computer with the server on it | **The Android and iPhone rows** (`DEV-*`). They are BLOCKED. `revenueos-web` never gets a setting that opens it to a network, whatever the answer is |
| Q-105 | Everything, with invented data: chat, clean-up after 30 days, voice with the mock. The notice of §9.2 is a draft and marked as a test version | **Every use with a real person's data**, and any real speech or model provider. The label "test version" may not be removed before the texts are approved |

## B. Decided by the orchestrator

| ID | Half | Question | Decision [O] | If the owner objects | What it means for you |
|---|---|---|---|---|---|
| **Q-217 [O]** | b | Who turns a sentence into a goal proposal? | The Intent Interpreter that the blueprint specifies, as an agent in the separate agent process, with the mock model. Its answer is the typed `GoalDraft` (§4.2) | No reader. S06b has no conversation; goals are started by script | We build the real road now and drive it with a test model |
| **Q-218 [O]** | b | How much may reading chat messages cost, and from which budget? | From the customer's day and the month; at most 20,000 paise per customer and day, and half of that per person; one reading per conversation at a time | No model reads messages | Chatting can never use up the money your goals need, and nobody can silence the others. Test amounts, nothing is paid |
| **Q-219 [O]** | a | May the app show costs? S04 §13 says money never appears in an API answer | Yes, per goal, for owner and supervisor of that customer. Never the total of the whole platform | No cost page and no cost route; everything else of S06a stays | You can see what each goal has used and what is left. *See the note below* |
| **Q-220 [O]** | a | How do people sign in locally before the real sign-in of S09? | They choose a fixed test person, without a password, only on this computer, with a warning strip and the rules of §7 | No sign-in, so no usable app | Anyone at your computer can play any test person, and the screen says so all the time |
| **Q-222 [O]** | b | The exit asks for approval cards, but nothing can need approval before S07, and secure approval comes in S09 | One card component on invented examples, marked "component only", not in the real app; the full proof moves to S07 and S09 | Approvals count as not delivered, and the S06b gate stays open | You will sign S06b knowing that no real approval has been shown. *See the note below* |
| **Q-223 [O]** | b | Is voice part of S06, and how? | Yes, off by default and on only for tests: own recording, own server, a sample text instead of real recognition. The browser's own speech service and reading aloud stay forbidden | No voice in S06, text only | You can try the button and the privacy steps, but it will not understand you yet |
| **Q-224 [O]** | a | The three upload-size tests are excluded for S04 (D-67), S05 asks for one more stage (Q-194) | No further exclusion. S06a has the first entry server, so they run there | The same: they count, and the gate is red until they pass | A known gap is closed instead of being postponed again. *See the note below* |
| **Q-226 [O]** | a, b | Are the hosted jobs required for a merge? | Yes, as D-68: `web` and `web-e2e` from S06a, `gate-fi-s06` from S06b | Yes | No change goes in while one of these checks is red. The switch itself is set on GitHub by whoever has that right |
| **Q-228 [O]** | a | Live updates: ask every 2 seconds, or keep a stream open as the blueprint says (with Q-36)? | Ask, with the cursor that exists; a stream later if measurements need it | The same | News can be up to about two seconds late, and fewer parts can fail |
| **Q-229 [O]** | a | Goal list, wider goal answer with `allowed_commands`, plan route | As in §3.2, no new database right. `GoalReadV1` gets more fields and stays V1 | Only the wider goal answer | The screens can show your goals at all; today the server gives only a status |
| **Q-230 [O]** | b | Rules of a proposal (with Q-35) | Kept on the server, 30 minutes, one open per chat, only its author may confirm, one goal at most. **Locked as soon as its author has written something newer** | The same | Pressing twice, or on two devices, starts one goal, and never one that you have just corrected |
| **Q-231 [O]** | a | Where does the session live (with Q-38)? | One small server program around the API, in the same process; a cookie that scripts cannot read, a CSRF token and a session name without rights. It ends 30 minutes after the last act, at the latest after 8 hours | The same | The secret for signing in never reaches the browser, and an open page alone does not keep you signed in |
| **Q-232 [O]** | a | Own pages for goals, plan and costs, although UX wants one workspace? | Read-only sheets with their own address. In S06a the list of goals is the start page | The list of goals only | You get overviews, but no CRM screens and nothing to edit |
| **Q-233 [O]** | b | A goal is blocked because its text was unclear. How does it go on? | Take the text over into a new proposal; the old goal stays as it is | The same | You do not type it again, and no old goal starts by surprise |
| **Q-234 [O]** | a | Show findings of the monitor? | No. They cover all customers and are for operators. Only "No news for 20 minutes" from the goal itself | No | You see that something hangs, not the technical reason |
| **Q-235 [O]** | a | Which packages, and which rules (§14)? | Only `vue` 3.5 and `vue-router` 4.6 in the shipped app, proved on the built files; 7 days old, exact versions, no install scripts, licence list; MPL-2.0 only for tools | The same, and MPL-2.0 needs its own approval | Little foreign code in the app you use |
| **Q-236 [O]** | b | The blueprint wants a repeat key stored for voice uploads | Ask for the key, store nothing | The same | No trace of a voice stays, not even a fingerprint. A repeated upload is simply read again |
| **Q-237 [O]** | a, b | Order of S05 and S06, which both change contracts and tables | S06a does not wait for S05, but both wait for the signed S04 gate before a merge. Where both change the same file, S05 goes first. S06b comes after both. The next free contract number is taken at the merge | S06 code starts only after the S05 gate | You can see your goals on a screen earlier, without one stage breaking the other |
| **Q-238 [O]** | a, b | One stage or two halves? | Two, with their own tests, demo and gate (§1.2). S06 is finished only when both gates are signed, and S07 waits for both | One stage with one gate, after S05 | You sign twice, each time for something you can see working |
| **Q-239 [O]** | b | The blueprint's answer envelope (§10.4: summary, confidence, evidence IDs, state version) | Not in S06. Cards have closed kinds and values, the words are in the app. To be decided again when a model's text is shown for the first time | The envelope is written into contract 0.9.0 with empty fields | No invented confidence on the screen |
| **Q-240 [O]** | b | The blueprint's questions ("What did you spend yesterday?", "Why did the agent not …?", "What changed?") | In S06 they all lead to your goals with their buttons; no real answer | The same | You find cost and history per goal by pressing, not by asking. Real answers are a later project |

**Note on Q-219, Q-222 and Q-224.** They touch something that a signed or ratified document has fixed: S04 §13 (no money in API answers), the exit criterion of S06 in the blueprint, and D-67. The orchestrator's decision is enough to go on building. For the gate I recommend **one explicit sentence of the owner for each**. Without it, use the state "if the owner objects".

## C. Registered questions that S06 must close

All rows are **[O]** with the meaning above, except Q-105, which is open (table A).

| ID | Half | Decision [O] | If the owner objects |
|---|---|---|---|
| Q-33 pause all | a | One pause per running goal, with an honest result list; blocked goals are left out and named. Stop only for one named goal. A single emergency stop comes with S07, when something can go out | The same |
| Q-34 chat history route | b | `GET /v1/conversations/{id}/messages` | No history |
| Q-37 approval details | b | Not in S06; hand the list of missing fields to S07 | The same |
| Q-39 kinds of cards | b | Closed list in contract 0.9.0; unknown kinds have no button | The same |
| Q-40 source of the words | a | `apps/web/src/text/en.ts`, starting from UX §5.9 | The same |
| Q-114 browser versions | a | Present and previous main version of Chrome and Edge; iOS and Android: present and previous | Present version only |
| Q-115, Q-116 screen readers, other browsers | a | NVDA, TalkBack, VoiceOver on iPhone; all others best effort | The same |
| Q-117 languages | a | English in S06. The second language stays unnamed: the blueprint says Tamil "later", and the owner should name it | English only |
| Q-118 send transcripts by themselves | b | Never | Never |
| Q-119 length and storage of voice | b | 60 seconds, never stored | Voice off |
| Q-120, Q-121, Q-122, Q-123 | a | Drafts only in the open tab; no waiting pause; no push; no audit export | The same |
| `CAPABILITY_POLICY.md:201` (no ID): may the security role chat? | b | No | No |

## What to ask the owner for

1. **Now, because it takes time:** Q-227 (people and devices) and Q-221 (phones).
2. **With the S04 gate or before the S06a gate:** one sentence each for Q-219 and Q-224.
3. **Before the merge of migration 0007:** the approving review for Q-225.
4. **Before the S06b gate:** one sentence for Q-222.
5. **Before any real data:** Q-105 with the legal texts.

## Blueprint against kickoff

No hard contradiction found. The blueprint wins, as `AGENTS.md` says.

- The kickoff calls the product "chat/voice-first" (line 9); the blueprint says text always works and voice is an option (§1.3). Used: the blueprint.
- The kickoff describes only S00 and S01, so S06 follows the blueprint alone.
- The blueprint allows S06 beside S04 and S05 (line 1233). `AGENTS.md` says that no stage advances without its gate. Used: work on branches, no merge before the S04 gate (Q-237).

The places where the design leaves the blueprint are listed in its §19, each with its question.
