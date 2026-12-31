# Code review of C7 (conversation, proposal, cards): `38bdaf1`, `9dc9153`

Reviewer: independent, not the author; nothing changed in any other tree. State read: `9dc9153` on `claude/s06-ui-b`.
How: reading, plus single browser tests and own probes on the built app, `nice -n 19`, one core, one worker.
Probes: `revcode/probes/rev7.spec.ts` to `rev11.spec.ts` beside this file (they print what they see; they are no regression tests).
**State at `6764a45`:** type check, unit tests, the browser tests `talk`, `approval`, `goals` and `one-session` (wide) and the mutations were run by me (last sections); lint of all files only at `7047aad`. **Not run by me:** the whole browser suite of C7 (the author ran it on `304ab4f`: green), and C7 in front of C3.

## Verdict

At `9dc9153`: **not ready** (D-01 to D-04, and D-05 before S07). At `6764a45`: **all of D-01 to D-12 and E-01 to E-04 are fixed.** Open are two tests that should come before the merge (C20, C13) and F-01, low; see the last section.

## The four questions

| Question | Answer |
|---|---|
| Can anything but the person's own click start a goal? | No code path does: `confirmProposal` has one caller, the button. "yes", "ok start" and "approve all" start nothing, nor does Enter held down in the text box (own tests and probe). **But a second tap meant for "Newest message" can land on "Start this goal" (D-01).** |
| Does a proposal start with other values than those shown? | The request always carries the hash of the object that is drawn. **But the drawn values can be replaced without a word just before the click (D-02)**, and two fields are folded away (D-07). |
| Text that becomes a button, link or markup? | None found. No `v-html`, `innerHTML` or `insertAdjacent*` in `src`; foreign text goes through `PlainText`; unknown cards and authors have no button. Some invisible signs are not drawn (D-08). |
| "stop" typed as text | Changes nothing and brings the buttons. Weak spots: a card without goals (D-09) and what is said when nobody reads the message (D-10). |

## Findings

### D-01 HIGH: a double tap on "Newest message" can start a goal that nobody has read
`src/pages/TalkPage.vue:120` and `.newest` in its style. The button floats over the end of the list. The first tap scrolls to the proposal and removes the button; the second tap hits what is below it.
Proven at 430 x 915, two taps 150 ms apart on the same point: **one confirm, one goal**. The two buttons overlapped by 6 to 14 % at the widths 390, 400, 412, 430 and 460, and by 0 % at 500 to 700. At 768 x 1024 "Change something" and "Dismiss" lie there instead.
**Fix:** keep acting buttons from ever lying below it (a row of its own instead of floating), and ignore a press on "Start this goal" for a short time (about 500 ms) after the card appeared, moved by our own scrolling, or changed.
**Missing test:** two taps on the overlapping point at 430 x 915, no confirm.

### D-02 MEDIUM: new values under the same proposal ID replace the old ones silently, and Start stays live
`src/state/conversation.ts:82`, `src/cards/ProposalCard.vue`. If a page of news brings the same `proposal_id` with another hash, the numbers change in place: no notice, no lock.
Proven: 25 became 250 through polling, the next click started a goal with 250. After a 409 `proposal_changed` there is a notice, but Start is live at once.
By the design a stored proposal never changes, so this needs a server fault. The app already handles `proposal_changed`, and the approval card locks in the same case.
**Fix:** keep the hash that was drawn first. If another one arrives, say "This proposal changed since you saw it" and lock Start until the person says that they have read it.
**Missing test:** the change arrives by polling, not by a 409.

### D-03 MEDIUM: Dismiss speaks as if a goal were being started
`src/state/conversation.ts:220` and `:232`, `src/cards/ProposalCard.vue` (`phase`, `unknown`). `dismissProposal` uses the same state as confirming.
Proven: (a) while Dismiss is on its way the card shows **"Starting…"** and the live region says it; (b) if the Dismiss request is lost although the conversation can be read, the card says **"We do not know yet whether the goal was started"**, still there 15 s later, with no confirm ever sent.
**Fix:** keep which act it was (`act: 'start' | 'dismiss'`) with words of its own; after a lost Dismiss and a good reading, say that the proposal is still open.
**Missing tests:** both cases.

### D-04 MEDIUM: Dismiss at the wrong moment leaves "a start is still on its way" for ever
`src/state/conversation.ts:179` and `:217-233`. After a lost confirm `askOn` waits 5 s. If Dismiss is running when it wakes, it returns ("pressed again: that one finds out"), but `dismissProposal` never calls `settle(id)`.
Proven twice: 12 s after "Proposal dismissed", and 8 s after "You started this goal", `revenueos.open` was still `0 0 0 1`. In the first case signing out then asked "The start of a goal is still on its way". By reading: a reload also reports an unconfirmed start.
**Fix:** settle from what was read (each time a proposal arrives that is no longer open), or let `dismissProposal` settle or hand back to `askOn`.
**Missing test:** Dismiss held for 6 s after a lost confirm.

### D-05 HIGH for the component, not in the built app: the approval card can approve what was not read
`src/cards/approval/ApprovalCard.vue:124-131`, `:47-50`, `:33`.
- (a) **Double click on "I have read it again" approves.** That button goes away and "Approve once" moves into its place. Proven, two clicks 120 ms apart: the changed request `sha256:bbb…` was approved.
- (b) **"Send the same decision again" sends another decision.** No answer to "approve", then the request changes, then "I have read it again": the only button left is "Send the same decision again", and it approves the **new** scope with a new key. Proven by setting the prop from the test.
- (c) By reading: only `scope_hash` is compared. Other text, cost or recipients under the same hash replace the old ones without a lock.

**Fix:** (a) fixed places for the buttons and a short time without effect; (b) bind `last` and `lost` to the scope they were made for, and drop them when it changes; (c) compare the whole request.
**Missing tests:** all three. Design §8.7 asks for "buttons locked until the person has seen it".

### D-06 MEDIUM: "the goal was not started" claims more than the app knows
`src/state/conversation.ts:185`, `:212`; text `proposal.not_started`. After a lost confirm one reading that says `open` is taken as proof, and the mark for an open start is removed. The request can still arrive, for example behind a slow proxy or after our own time limit of 15 s.
Proven: the card said "the goal was not started"; the old request was then delivered; 202, one goal. The card corrected itself after 2.4 s. After signing out nobody would be told.
**Fix:** "It has not started so far. It can still arrive." and keep the start as open until the proposal is closed or has expired, or at least for longer than the time limit.

### D-07 MEDIUM: two values of the goal are folded away
`src/cards/ProposalCard.vue`, `<details>`. Meetings wanted and the number of sources stand under "The whole text of this goal", whose name does not say so. Proven with 5 meetings and 5,000 sources: neither visible. Design §4.3: the card "shows every field".
**Fix:** put them into the list, or at least whenever they differ from 0 and from the default. Otherwise the owner decides on the exception.

### D-08 MEDIUM: some invisible signs are not drawn
`src/text/visible.ts` (from S06a; it matters now because this text becomes the goal). Proven not drawn: tag characters U+E0000 ff. (whole hidden sentences), U+00AD, U+034F, U+3164, U+2028, U+180E, U+2800. A text with a hidden "contact them" in tag characters was sent without a hint, and the card's "whole text" would not show it.
The contract accepts them, so the answer is to draw them, as design §8.1 does for signs without width.
**Fix:** draw `\p{Default_Ignorable_Code_Point}` except U+200C, U+200D and the variation selectors U+FE0E and U+FE0F, plus U+2028, U+2029 and U+2800.

### D-09 LOW: "Stop with these buttons" can come without any goal and without a reason
`src/cards/ButtonsCard.vue:15-18`. If the goals cannot be read, the failure is swallowed. Proven: title and "Text changes nothing", no goal, no sentence, no "Try again".
**Fix:** say that they could not be loaded, with "Try again" and a pointer to the buttons at the top. Also for C11: the fake sends at most 10 goals. With 12 goals and "stop everything" the card showed 10 and did not say that there are more.

### D-10 LOW: typed "stop" while nobody reads
Texts `limit.text`, `not_read.text`, `talk.not_read`. With the reading limit reached, the answer to "stop" is "Your goals are not affected". True, but no word about how to stop.
**Fix:** add "To pause or stop, use the buttons at the top."

### D-11 LOW: an unconfirmed message locks the card for good, and a reload loses its text
`src/state/conversation.ts:143-148`, `src/pages/TalkPage.vue:108-114`. After a lost message the card says "Wait until it is read", but waiting does not help; only "Send again" and Dismiss do. There is no "Edit" for it. After a reload the text was gone from the box and from the conversation (proven).
**Fix:** a sentence that names "Send again", and keep unconfirmed text in the draft store until it is confirmed.

### D-12 LOW: small things
- `src/router.ts`, `src/frame/AppFrame.vue`: for a role without the right to write, `/` still mounts the conversation for a moment and asks `GET /v1/conversations` (proven for the security role). By reading, the same with a 0.8 server.
- `src/talk/TextBox.vue`: `enterkeyhint="send"` on a phone, where Enter makes a new line. Holding Enter down sends once and then complains "Write something first." (proven); skip `event.repeat`.

## Checked and right

- 20 selected tests of the author, each in both sizes: 40 passed (N6-05, -11 to -15, -23, -33, -43, lost start in all forms, approval card changed).
- One key for each proposal; pressed twice and on two devices gives one goal.
- The lock holds for a message on its way, unread, unconfirmed or last in the list; a stale "nothing unread" cannot open it, because the last message is still the person's.
- A damaged proposal is dropped as a whole; `outbound_enabled` other than `false` gives a card without a button.
- Session change: conversation, proposals, keys and running acts end with their session.
- `1a65196` and `5ca8f81`: read only, right, no finding.

## Still open

1. Whole browser suite and mutations on the final commit. First mutation to try: the lock check inside `confirmProposal`, which no test guards by itself, as the author says.
2. The app in front of C3.
3. C4 must confirm that refusals (409, 429) are not stored under the idempotency key. The app keeps one key for each proposal; if they were stored, a proposal refused once with `proposal_outdated` could never be started. The fake does not store them.

## Second look: `7047aad` (`8f2de3f`, `e44017f`, `565af2a`, `7047aad`)

Read in full, then run by me on a fresh build: type check and lint exit 0, 202 unit tests passed, 86 selected tests of the author passed (43, wide and phone), 14 own probes (`revcode/probes/rev12.spec.ts`).

| Finding | State | Seen by me |
|---|---|---|
| D-01 | fixed | "Newest message" no longer lies over the messages. Start, Dismiss, Approve, Reject, Resume and Stop goal count only after 600 ms standing still, in full view, with the same content. They can still be pressed at 320 x 256, 640 x 320, 360 x 740 and 1366 x 768, by keyboard too. |
| D-02 | fixed | 25 stays on the card when the server has 250; the card locks for good; Dismiss still works; no goal. |
| D-03, D-04 | fixed | Own words for Dismiss. A closed proposal closes its open start. |
| D-05 | fixed | The three cases of the first look have tests, which I ran. |
| D-06 | fixed | "We don't know yet whether the goal was started." The app went on asking (9 questions in 32 s, together with the normal ones); pressing again used the same key; one goal. |
| D-07, D-08 | fixed | Sources and meetings are lines of the card. All ten invisible signs of my probe are drawn; Devanagari and emoji joiners stay. |
| D-09 to D-12 | fixed | Unconfirmed text survives a reload, and is gone when another person signs in, also if the page stays open. |

Three points found while reading `e44017f`, all fixed in `565af2a` and `7047aad` and probed:
- E-01: the approval card kept "Approved once by you" when the request below it changed.
- E-02: a proposal that ran out by our clock hid that its start had no answer, and offered "Write it again".
- E-03: a press that does not count yet was silent. It is now said and shown.

Open:
- **E-04 LOW**, `src/cards/ProposalCard.vue` (`phase`): a start without an answer, then a Dismiss without an answer. The card says only "No answer came. The proposal is still open. You can dismiss it again." That the goal may have started is no longer said there. "Nothing has started" stays away and signing out still asks, so nothing false is claimed.

`2132348` (read only): E-04 is fixed. The card tells both, the unanswered start and the unanswered dismissal, and has a test.

**The author's full run on `2132348` was red once:** 314 passed, 20 skipped, 1 failed (N6-31 "cold start offline", wide, at its first check: the goal is not shown within 7 s). By my mistake my mutations of S06a ran at the same time, so that run was not alone on the machine. The cause is not known. A full run without anything beside it is needed before the merge.

**Second full run of the author, ended 18:08 UTC:** 315 passed, 20 skipped, exit 0 (I read the log, I did not run it; nothing of mine ran meanwhile). The run was on `304ab4f`; the load was 7.5 at the start and 11.7 at the end (author's figures). The red N6-31 did not come back, its cause is unknown. My guess that a build ran at the same time does not hold: the author says that they built nothing then, and that the run used a copy built once before the tests. `304ab4f` (read only, tests only) keeps the requests and the page of every failed test. `6764a45` (read only, two test files) lets the fake server refuse an incomplete build.

## Mutations of `6764a45`

23 mistakes, one at a time, in my own copy; the control is green. **17 were noticed by a test, 6 were not** (C03, C08, C13, C14 and C20 turned nothing red, C06 only the type check, because something became unused). For all six the code itself is right.

**Three gaps in the tests.** My tests in `s06/revcode/probes/rev14.spec.ts` pass on `6764a45` and turn red with the mistake.

| | The mistake that no test notices | What a person would meet |
|---|---|---|
| C20 | a typed "yes" presses "Start this goal" | Text would start a goal, against N6-12. The test for N6-12 types before the button has stood still for 600 ms, so the press does not count and the test passes with the mistake. **Fix:** wait until the button is ready, then type |
| C13 | the unconfirmed message of another person stays | It lies in the tab of the next person. N6-54 tests only the draft |
| C06 | the answer "proposal changed" does not lock | If the news cannot be read right after it, "Start" can be pressed again. The server would refuse again |

C20 and C13 should be closed before the merge.

**Three without harm, judged by reading:** C03 (in both cards a change of the content also locks the buttons), C08 (one question at a time, and every decision is followed by a new look; my probe for it did not reach the place and proves nothing), C14 (`closeDraft` has already deleted the same text; my probe passes with the mistake too).

The ten tests that I wrote for S06a (`rev13.spec.ts`, see `REVIEW_CODE_A.md`) also pass on `6764a45`. **F-01 (low), the warning about the end of the session that is spoken too early, is here as well.**
