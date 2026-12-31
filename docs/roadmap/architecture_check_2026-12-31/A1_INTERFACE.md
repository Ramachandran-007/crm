# A1: how people talk to the system

> **Status: design only, saved on 2026-12-31. Not in force, not signed, not built.** Written by one of six agents that each checked one area. Decisions in it are proposals; which of them count stands in `BUILD_PLAN.md`. Line numbers belong to the versions of that day.

2026-12-31. Design only; nothing was built, run or changed. **Marks:** (C) read in code or a document, (W) from a web search summary, the page itself not opened, (F) page opened, (U) design, untried.
**Short names:** B = master blueprint v2; UX = `docs/product/UX_CONTRACT.md` (frozen); POL = `docs/security/CAPABILITY_POLICY.md`; S05 to S10 = the present drafts; WEB = `s06/tree/apps/web` (branch `claude/s06-ui-b`, not merged). Numbers after a colon are lines. Every value without a source is a **proposal**, every goal a **target**.

## 1. What exists

| Topic | Where | Enough? |
|---|---|---|
| Text to goal: sentence, typed draft, server card, click | S06 §4 (S06b) | Yes, as a design. Only starting goals and pointing to buttons; no answers to questions (row below) |
| Voice | B §1.3, §8.4; UX §8.2; S06 §9. Slot in `WEB/src/voice/index.ts` | Yes for push-to-talk with a mock. One rule on the space key is unclear (§2.1) |
| Touch and keyboard rules | UX §11 (:330: no single-character shortcuts), S06 §10 | Partly: no list of shortcuts, no list of touch gestures |
| Hand gestures by camera | Nowhere. S06:477-478 switch the camera off by header | Missing on purpose; the decision is not written down |
| "Yes" typed or spoken approves nothing | B §1.2; UX §5.4; S06 N6-12, N6-37; S07 N7-15 | Yes |
| Protection of a button against a second tap | S06:399; `WEB/src/ui/AppButton.vue:39-52` | **Partly, one hole:** another window on top (§2.3) |
| Approval card | S07 §5.4; component on fixtures in `WEB/src/cards/approval` | **Partly:** the decision does not bind everything the card shows; the component does not fit S07's form (§2.3) |
| Page headers, frames, forged HTML | S06 §8.1, §8.2 | Yes, except the sentence S06:487 |
| Colours by tokens, contrast test | `WEB/src/ui/tokens.css`, `tests/unit/look.test.ts` | Good base; no customer theme |
| Layout chosen by the customer | Nowhere. UX:353 forbids "configurable widgets", S06:612 "no board, no chart" | Missing, and in conflict with the owner's wish |
| Public API description for own clients | None: `openapi_url` is off (S06:162) | Missing |
| Notifications | B:862 and UX:288-290: fixed texts, no acts. Off by Q-122 (S06:95). S10 §12.2: alarms for operators only | Rules yes, **nobody builds it** |
| Inbox "needs you" (UX region R8) | S06:95 sends it to S07; S07 E11 builds only a list of approvals | **Missing: no owner** |
| "What did you spend yesterday?", "What changed?", "Why did the agent not …?" | B:78, :79, :110. S06:283 and Q-240: "a later project" | **Missing: no stage has them** |
| What an agent did, on what evidence | Rows exist: `agent_runs`, `model_calls`, `tool_calls`, `policy_decisions`, `usage_settlements`; the app login may read all five (C, `role_catalog.py`). Evidence: S05 §9.4 | **Partly: the facts are stored, no route and no screen shows them** |
| Refused messages | S07 §9 (`action_refusals`, states and reasons) | Yes |
| Feedback right / wrong / corrected | No table, event, route or screen in S05 to S10 | Missing |
| Correcting an identity, merging companies by hand | S05:30 gives it to S06; S06:98 refuses it | **Missing: no owner** |

## 2. Decisions

### 2.1 Ways to give orders

**One rule for all:** every way in ends at the same typed command, and the server decides alone. A way in never carries a right. The three classes:

| Class | Examples | May be started by |
|---|---|---|
| **A. Changes only the screen** | Next, back, close, scroll, open evidence, stop reading aloud, **end** a recording | Everything that is allowed at all |
| **B. Holds work back, can be undone** | Pause, pause all | Button; keyboard shortcut with a modifier. No motion, no camera, no sound |
| **C. All else** | Start, resume, **stop a goal**, approve, **reject**, withdraw, release a stop, opt-out, rights, deletion, layouts for others, **starting** the microphone | A press on the server's card or button (pointer, or key while that button has the focus). Approvals and releases also need step-up |

**Your starting view holds in its core and is wrong in four details:**

1. **"Stop" is not harmless.** In our words Stop = cancel. It is final (S06 §11; UX §6). So a shortcut may pause, never stop.
2. **Pause is not free either.** A supervisor needs step-up to resume (POL:92), an owner too if the goal has outreach (S07:636). A false pause is a small outage that the same person may not be able to undo. So class B asks for a deliberate modifier key, and "pause by camera" is out.
3. **Push-to-talk is not harmless.** It records whoever is in the room. B:99 asks for an "explicit user gesture"; there this means a press or a key, not a wave of the hand. *Ending* a recording is class A.
4. **"Next" is harmless only if it never lands on a decision.** On a list of approvals it goes to the heading of the next card, never to its button, and nothing opens by itself after a decision.

**Evaluation of each way:**

| | Touch | Keyboard | Hand signs by camera | Voice (S06b) |
|---|---|---|---|---|
| Use here | Main way on phones | Main way on Windows, and for screen readers | Small: hands full, or no touch possible | Long sentences on a phone |
| Accuracy | A tap is certain | Certain | Not certain. Google's ready-made set has 7 signs and "none" (W, ai.google.dev). For one small model on the public HaGRID data an F1 of 86.4 is reported, and that is *without* the class "no sign" (W, search summary), so it says nothing about false triggers. Rate of false triggers in our use: no source, not measured | Transcript is always read by the person before Send |
| Accessibility | WCAG 2.5.1: every multi-finger or path gesture also as a single tap; 2.5.7 the same for dragging (W) | 2.1.4: single letters must be switchable or work only with focus (W); UX:330 forbids them | 2.5.4: every motion also as a button, and it can be switched off (W) | Text always works |
| Phones | Edge swipes belong to the system (back). We take none | – | Camera held in the hand that should sign; battery; heat (not measured) | Hold, or press to start |
| Windows | Touch screens as phones | Conflicts with system keys must be tried in the matrix | Many office computers have a covered or no camera (not checked) | As phones |
| Privacy | Nothing | Nothing | Pictures of a home or office and of bystanders | Own server, thrown away (S06 §9) |
| Accidental | Low; dangerous buttons have the 600 ms rule | Low with a modifier; held keys must not count twice | High: hands move while people talk | Text is not sent by itself |
| Faking | Somebody holds the unlocked phone | The same | A photo, a video call on the same desk, a person behind you | A recording. Hence no rights by voice (B §8.4) |

**Decisions**

- **Touch, now:** tap; hold to talk (exists); swipe down closes a sheet, beside its close button. No other gesture. No shaking, no double tap for an act, no swipe on a goal that pauses it: "Pause all" is one tap already.
- **Keyboard, now:** Tab, Enter, Esc as built. A small table of shortcuts in one file, each with a modifier, can be switched off and changed: pause all, go to the text box, list of shortcuts, next and previous heading. First proposal `Ctrl+.` for "pause all"; whether it is free in Chrome and Edge on Windows and beside NVDA is not checked and is a row of the matrix. No shortcut for anything of class C. **The space key records only while the talk button has the focus.** S06:566 says "the button or the space key is held" without this; taken literally, every space in the text box would record.
- **Camera: not now, and not on a page that can approve.**
  - *Reasons:* S06:478 gives `camera=()`. Such models run in the browser as WebAssembly, for which our policy would need `'wasm-unsafe-eval'` (W, W3C mailing list), and at about 17 MB of model files (sum of palm and landmark detector in Qualcomm's conversion, W; the size for browsers was not found) they stand against our limit of 150 KB program. We would weaken the page with the approval card for a convenience.
  - *What people who cannot touch get today:* the system's own help. Android's Camera Switches map face gestures to "next" and "select" (W, support.google.com); iPhones have eye tracking (W, apple.com). It works on ordinary, named buttons, and we never get a picture. So the duty is: **every function is an ordinary button.** We have that already, and it goes on the device list for people.
  - *Honest:* with that help "select" presses any button, also Approve. That is right: it is the person's own way of pressing. The step-up decides who it is.
  - *What would change the decision:* at least 3 of 10 people of a customer cannot do a task with touch, keyboard, voice and the system's help. Then: a page and address of its own with its own headers, no approval on it; pictures only in memory of that page, never sent (the header allows only our origin, and a test searches all requests for picture data); only class A, a sign held for 1 s, a visible frame while the camera is on, off by itself after 5 minutes. Target before use: at most 1 false act per hour of normal desk work, measured with people.
- *Two alternatives:* (1) camera signs for pause and next now: rejected as above. (2) No shortcuts at all: safest, but slow on Windows and poor for keyboard users.
- *Cost:* small; two files and tests. *If it fails:* a shortcut does nothing, the button is there. Offline a pause says so and is not queued (S06 §6.3).

**One hand.** B:105 wants submit, look, stop and approve on a phone with one hand; UX §3.1 and the build put Pause and Stop at the top, the far end for a thumb. Not changed now. Measure with people in the device record: target 95 % pause within 3 s with one hand. Missed: below 600 px the safety bar moves to the bottom, directly above the text box.

**Questions in words.** "What are my agents doing", "what changed", "what did you spend", "why not" are read as a **closed kind of question** and answered by code from the rows of §2.4 and §2.5. No free text of a model. This needs new kinds beside `wants_control` in `GoalDraftAnswerV1` (S06b, C4b): `asks_status`, `asks_changes`, `asks_costs`, `asks_why`, each with a goal or a period that is quoted, not invented. Add them before 0.9.0 is frozen, even if the first answer is only a link to the right page.

### 2.2 A UI that each customer designs freely

**Decision: four steps of freedom. Each step gives more shape and never more rights.**

| Step | Who designs | How | When |
|---|---|---|---|
| 1. Look | Person, later the company | Theme: values of a closed list of tokens (colours, density, corner, one of three type sizes) | Now, on fixtures |
| 2. Arrangement | The same | `LayoutV1`: which of **our** blocks stand where, for narrow and wide screens. Data, not code | Now, on fixtures |
| 3. "Design it for me" in words | Person | The sentence becomes a `LayoutV1` draft by the same rule as a goal: the model points to block names, code checks, preview, the person presses *Use this*. The model sees names of blocks, never business data | After S06b |
| 4. Something entirely their own | The customer's programmers | Own client on a described API, own address | After S09; needs the owner |

So the honest answer to "design everything, anything": in our page anything that can be made of our blocks and tokens; without limits only in a client of their own, which can then do less.

**`LayoutV1`** (U): version; per width a list of regions `main`, `side`; per region an ordered list of `{block, size, options}`; at most 12 blocks per page and 16 KiB. Blocks at the start: list of goals, one goal, timeline, plan, costs, conversation, "needs you", summary, accounts (S05), work record. Options are closed values. **No free text, no address, no picture, no goal ID, no HTML, no CSS, no script, no formula.** An unknown block shows "needs a newer version", the others go on. A layout that is not valid is refused as a whole and the standard layout is shown.

- **Rights:** a block asks the same routes as now. A block that the person may not see shows "you may not see this"; it is never an answer with less checking. Choosing "costs" as security role gives 403 as today.
- **Theme:** only `#rrggbb` and closed names, set through the script interface for custom properties, so the page policy stays as it is. Raw CSS is refused, because `position`, `opacity` or `content` can hide or forge. The contrast rules of `look.test.ts` run as a check on every theme: 4.5:1 for text, 3:1 for edges. If one fails, it is not saved and the pair is named.
- **Where it is kept:** first in `localStorage` of the device, like language (S06 §6.2); it holds nothing private. No table, no right. The default for a whole company needs a table and the right `layout.set_default` (supervisor); that comes with the next free migration after 0007.
- **Emergency:** the address `/?plain=1` and a link in the account menu show the standard look and layout. Neither can be hidden.

**What can never be customised, moved away, renamed, coloured or covered.** It lies in the frame around the layout; the layout is drawn only inside the middle:

1. Safety bar: pause, stop, from S07 the company's stop, and "had already started".
2. Who is signed in, for which company, test strip, connection sign, warning before the session ends.
3. The number of things that wait for a person, engaged stops, "held up", a supervisor entered by an operator (S09:314).
4. Every card with a decision: proposal, approval, resume, stop, release, opt-out. Whole, in our words, fixed colours, fixed order.
5. The evidence view with "Text from a source", the marks "test", "mock model", "expired", "not confirmed".
6. Refusals with their request number, and "Compare with the standard view".

The frame and the cards set all their colours themselves (class `trusted`, own fixed values), because custom properties are inherited. A theme therefore cannot make a warning look like the background.

**Alternatives.** (1) *Customers bring CSS or HTML:* most freedom, and every rule above falls. Never in our page. (2) *Foreign widgets in a sandboxed frame inside our page:* technically possible with `sandbox="allow-scripts"` from another address; together with `allow-same-origin` on our own address the sandbox can remove itself (W, Mozilla). It would still need `frame-src`, could show a forged approval card in its own area, and leads people to trust our frame around foreign content. **Not now;** sign for it: a paying customer needs something that steps 1 to 4 cannot do. Then never on a page with a decision card, no data handed in, a fixed border "Not from Revenue OS".
**Framing our page in a customer's portal: never** (`frame-ancestors 'none'` stays, S06 §8.2).

**Own client (step 4).** An API description with only the routes such a client may ever use. Its rights = the person's rights **and** a closed list for clients. Never on that list: approve, reject, withdraw, resume, release a stop, roles, rules, export, deletion, step-up. Pause and pressing a stop are on it. For a decision the client opens our page `https://…/approvals/{id}` in a full window; it gets no answer but the state it can read. The decision route accepts only our own session cookie with CSRF token and exact origin, never a bearer token.

**Cost:** two contracts, one renderer, one more thing per block to test. **If it fails:** the standard layout; the frame does not depend on the layout code (separate mounting, own error boundary).

**In conflict with a frozen text:** UX:353 forbids "configurable widgets". The blueprint only says that no dashboard is *required* (B §1.2). *Proposed question (no number): may a person arrange our own read-only blocks and themes, with the frame of this section fixed? Default until answered: built on fixtures, switched off.*

### 2.3 How a forged or hidden approval is prevented

What stands already: letters only, no HTML, one Trusted Types policy, no frames, buttons only from card kinds, `scope_hash`, second person (Q-243), step-up. **Four gaps:**

**G1. Another window on top (S06:487 is too strong).** "`frame-ancestors 'none'` and `X-Frame-Options` stop clickjacking" is true for frames only. "DoubleClickjacking" (2025) works with a second *window*: the victim double-clicks in a small window, the first click closes it, the second one hits the button of the real page behind it; frame headers and `SameSite` do not help (W, thehackernews.com and others). Our 600 ms rule would help, but its clock runs too early: `AppButton.vue:39-52` looks for things on top **inside** the page and never asks `document.hasFocus()` (C; searched, no hit in `src`). Behind the small window the button has long been "ready". *By reading; not tried.*
→ **The 600 ms count only while the page has the focus, start again at every return of the focus, and a press by a held-down key never counts** (`event.repeat`, and key down before the button was ready). It concerns starting, resuming, stopping, approving, releasing.

**G2. The decision binds less than the card shows.** `ApprovalScopeV2` (S07:415) has person, text, purpose, rules, tier and end. The card also shows why, evidence, impact, cost, `warnings` and `would_be_refused` (S07:425-441). The decision sends only `scope_hash` and `policy_version` (S07:445). If S08's warning "somebody at this company has asked for no more messages" (S08:442) appears after the card was drawn, the old screen still approves. For free-mail addresses this warning is the **only** protection (S08:447).
→ The server gives `shown_sha256`, a hash over the whole `ApprovalCardV1` without the fields that depend on the viewer or the minute (`may_decide`, `would_be_refused`). The decision sends it back; the server builds the card again **in the deciding transaction, after the locks**, and answers 409 `approval_changed` if it differs. It is stored with the decision, so that later one can show what the person had in front of them. `scope_hash` stays as it is; the two do different work. Rejecting does not need it. *Limit:* a warning can still come one moment after the decision; that remains S08's known gap.

**G3. The ready component does not fit S07.** `cards/approval/request.ts` wants a text and a quote per evidence, `undo`, `cost_minor`, `left_minor`, and has no `warnings`, no `environment`, no proposer, no `would_be_refused`; S07 delivers evidence IDs and `cannot_be_recalled`. The component locks **Reject** until "I have read it again" is pressed (`ApprovalCard.vue:66`), while S07:464 says "Reject always works" and UX:147 wants a question in place. → S07's form wins; reject works at once with that short question. The card loads the evidence itself; if a quote cannot be loaded, *Approve* is off.

**G4. The way back from step-up has no address.** S09:366 returns to "the same card", but S06:381 has no address for one, and everything on the page is only in memory. → `/approvals/:id`, and `/stops/release/:id` for a list of stops.

**Also decided**

- Everything that a person must know stands on the card *before* the buttons, recipient and full text **open, not folded** (the component folds the text, `ApprovalCard.vue`, `<details>`). The buttons come last in the reading order.
- **One card at a time, no "approve all".** After a decision the focus goes to the result. S07's limit of 10 per goal stays (proposal of S07). In a product of another kind 93 % of all questions are accepted anyway and people stop looking (F, anthropic.com/engineering/claude-code-auto-mode). So fewer and better cards count more than more cards. Test with people: 10 cards with 2 planted wrong recipients; target: both found by 9 of 10 people.
- Copied look: a mail or page of an attacker can always *look* like ours. What it cannot do is decide. The help text says: "We never ask you to approve by mail, chat or phone. Open the app yourself."
- **What stays:** a harmful browser extension or program on the person's device can draw anything on our page. Page rules cannot stop that. What limits it: the second person, on another device, sees the server's text; the provider asks for the step-up on its own page. A step-up does not show *what* is approved; no design of ours says otherwise.
- Violations of the page policy go nowhere today (S06:514, on purpose). *Handed to the area "attackers and evidence":* a report route of our own that keeps only rule name, blocked origin and time, no address with IDs.

*Alternatives for G2:* (1) put the warnings into `scope_hash`: then a new warning would make the stored scope of an open request wrong. (2) Let the app compare only: the component does that already, but the server never believes the app (S06 §8.5).

### 2.4 Ambient: the right thing at the right time

**Decision: first a calculated list in the app; a push to the phone later and without content.**

- **"Needs you"** is worked out from the state each time and is not a store of messages. So it can never be out of date, a solved thing disappears on all devices, and no new table is needed. One line per goal and kind, sorted: reply that may be an opt-out; approval by its end; goal paused for money by its automatic end; blocked goal; outcome unknown; stop that is engaged. Each line opens the thing; none acts. In S05 it holds money, blocks and accounts for review; S07 and S08 each add their kinds.
- **"What happened"** for today, yesterday, 7 days or since a chosen time: written by fixed sentences from events, results and the ledger. **No model writes it,** so it costs nothing and invents nothing. This is the daily summary, and the answer to "what changed". It says what it does not cover ("replies are not part of this version").
- **Costs of a day:** B:78 asks "what did you spend yesterday?" S06:210 says: never a number of the tenant. The blueprint wins. *Proposed question: owner and supervisor see the sum of their own company per day; never one of the platform. Default until answered: only per goal, and the answer says so.*

**Push, later.** It needs an address with HTTPS (S10) and services of browser makers, so it is an outside effect: gateway, data map, owner. On an iPhone it works only for an app on the home screen (from iOS 16.4; W, webkit.org). The content is encrypted, but the service sees time, urgency and length (W, RFC 8030 and 8291).

| Rule (values are proposals) | Why |
|---|---|
| Fixed texts only: "Revenue OS: something needs you." No name, sum, goal, company; no number of cases | B:862, UX:288. A lock screen is public. The text must also stay true if somebody else has solved it: "Open the app to see whether it still does" |
| No buttons in it; it only opens the app, which asks who you are | UX:290 |
| At most one per 30 minutes and 6 a day per person; a newer one replaces the older one | Otherwise people switch it off |
| Quiet hours 20:00 to 8:00 in the person's zone, and the weekend; on by default | – |
| **Nothing of this breaks the quiet hours** | Everything that waits fails to the safe side: an approval that ends sends nothing, a money pause spends nothing, a reply holds the sending (S08 §7.2). What must wake somebody is an operator's alarm and stays with S10 §12.2 |
| Opt-in after a press; off on sign-out, end of the person, end of the role | UX:289 |
| Never sent for a thing the person has already seen or done | Asked again directly before sending |

*Alternatives:* (1) stored notifications with "read" marks: a second truth and a table full of hints. (2) Mail or chat messages to staff: content leaves our control, and "approve by mail" is the next wish. *What breaks if it fails:* nothing but time. If the list cannot be calculated it says "could not be read", never "nothing to do". *Sign for push:* in the pilot more than 1 in 10 approvals end unused although their person worked that day.

### 2.5 Understanding the agents

**Decision: one page per goal, "What was done", from stored rows only.** One entry per piece of work:

| The person sees | From |
|---|---|
| Who, for whom | `agent_runs.agent`, version; `policy_decisions.on_behalf_of` shown as "for you" or "for a colleague" |
| What | Task of the plan, tool, outcome in our words |
| On what | Numbers of the facts and links to `GET /v1/evidence/{id}` (S05 §9.4) |
| Why this result | The met and not met criteria with their rule version (S05 §7.3), reason codes |
| What it cost | `usage_settlements.charged_minor`, reserved if open; only with `goal.costs.read` |
| **What was refused** | `policy_decisions` with `deny` and reason; `model_calls.refusal_code`; from S07 `action_refusals` and blocked actions |
| What it may never do | Fixed text per agent from POL §7 and the rights in `agent_runs.rights`: "This agent may read this goal. It may not write to anybody, approve, or change rules." |
| Test or real | "Made by a test model" as long as it is so |

- **"Why" is never a story told by the model.** A study found that two reasoning models named what had influenced them in 25 % and 39 % of the cases (W, arXiv 2505.05410). So we show rule, fact and refusal. If no reason is stored, the page says "No reason was recorded", not a guess.
- **A refusal is shown as a protection, not as an error,** and says who could change it, or "nobody can allow this".
- Never shown: prompts, raw answers, tool arguments, names of internal rules, other companies. Refused answers have no stored text (C, migration 0005).
- Three depths: sentence, facts, numbers (versions, run number, request number). Security role: all but costs.
- *Alternatives:* a trace tool for people (built for engineers, holds technical content, S10); a summary by a model (needs checking of its own). *Cost:* one read route per goal, no new right, paged by 50. *If it fails:* the entry says "cannot be shown"; goals go on.

### 2.6 Feedback of the person

**Event `feedback.given` v1.** The app sends only `subject`, `verdict`, `reason_code`, `correction`, `seen_sha256`, `replaces`. The server fills in the rest. If what the person saw has changed: 409.

| Field | Content |
|---|---|
| `feedback_id`, `given_at` | Server, database time |
| `person_ref`, `role` | From the session. In the row; the outbox event has only the role |
| `subject` | Kind and IDs: `proposal_field` (S06b), `account_fact`, `account_result` (S05), `message_draft` (S07), `opt_out_hit` (S08) |
| `subject_sha256`, `made_by` | What exactly was judged; release and agent version that made it |
| `verdict` | `right`, `wrong`, `corrected`, `cannot_tell` |
| `reason_code` | Closed list per subject, for example `not_in_source`, `outdated`, `other_company`, `misread`, `wrong_tone`, `was_no_opt_out` |
| `correction` | Only for `corrected`: a value of the closed type of that field (number, code, date, result). **No free text,** so no names and no hidden orders |
| `replaces` | An earlier one of the same person. Rows are never changed |

- **Entered at the thing itself:** two small buttons "Right" / "Not right" under a fact, an account's result, a draft; in the proposal after "Change something"; with a rejection as its reason; after the answer "opt-out: no". Never a window that opens by itself, never before a decision, no stars, no smileys. One voice per person and subject.
- **It changes nothing by itself:** no fact, no result, no right, no prompt (B:386). It never goes into the context of an agent; the agent login gets no right on it. The page says: "Thank you. This is used to test our agents. It does not change this goal."
- **But then the screen must offer the act that does help.** "This account is wrong" beside a draft that goes to this account is absurd. Pause and Reject exist. **Missing: "Do not use this account in this goal"**, an act that only restricts, by owner or supervisor, without step-up. S07:395 takes every account that reads `qualified`; it must leave these out, also at the second decision before the send. This also closes the harmful half of what S05:30 and S06:98 push to each other. Merging companies stays out.
- **What the evaluation has to know:** one person can be wrong or mean harm; feedback becomes a test case only after a look by a second person; feedback on test data stays marked as such. Changed and dismissed proposals and rejections are stored already and are read there; they are not made into feedback.
- *Storage:* `feedback_entries`, insert only, tenant row security, next free migration after 0007. The events know only the aggregate `goal` today (`events.py:311-336`, C); S07 opens that in 0.10.0, `feedback` comes behind it.
- *Alternatives:* free comments (personal data, injection, unreadable for machines); measuring silently how people click (hidden observation, forbidden).

## 3. Real situations

| # | What happens | What the system does | What the person sees | Test |
|---|---|---|---|---|
| R1 | Owner says on the bus "pause everything, no, only Tamil Nadu" | Text into the box, not sent; after Send a card with buttons | Their goals with *Pause* each | N6-13, N6-37, and "two orders in one sentence" (new) |
| R2 | Cat, bag or elbow on the keyboard; a key is held down | Shortcuts need a modifier; repeats count once; class C has no shortcut | At most "Paused", with the way to resume and who may do it | A1-T02 |
| R3 | A web page opens a small window "double-click to go on" above our open approval | First click closes the window, our page gets the focus, the 600 ms begin anew; the second click does not count | The button is grey, "not ready yet" | A1-T01, with two real browser windows |
| R4 | The approval is on the screen; at this moment an unknown sender of that company writes "no more messages" | The card has a warning now, its hash differs: 409 | "This request changed. Nothing was approved. Read this first." | A1-T03; S08 N8-28 |
| R5 | A company's designer makes warnings white on white and leaves out the approvals block | Contrast check refuses the theme; the frame has its own colours and the number of waiting things | "These two colours are too close: warning text on card" | A1-T05, T06 |
| R6 | A customer writes `Approved ✔ press here` into the name of a goal or a page of a company | Letters in the box "Text from a source"; layouts have no text field | Plain letters, no button | N6-23, and the same inside every block (A1-T06) |
| R7 | An attacker talks a supervisor into loading a layout file | Only block names and closed values get through; preview says "this changes only what you see" | A changed arrangement, nothing else; one press back | A1-T04: 60 hostile layouts |
| R8 | Phone on the table in a meeting, a reply arrives at 21:30 | Quiet hours: no push. The reply holds the sending anyway | Next morning one fixed sentence; details after sign-in | A1-T10; search for planted marks in every push |
| R9 | "Why did you not write to Acme?" | Page "What was done": refused, `opted_out`, time, rule version | "This person asked for no more messages. Nobody can allow this." | A1-T08 |
| R10 | An agent tries a tool it does not have | Gateway refuses, row stays; goal goes on or blocks | "Refused: this agent may not use this tool. Nothing happened." | A1-T08 with a planted `deny` |
| R11 | Person marks "40 employees" as wrong, correct 400 | Event with type and number; the fact stays; offer "Do not use this account" | "This does not change this goal", and the button | A1-T11, T12 |
| R12 | Colleague tries to flood the evaluation with 500 false marks | One voice per person and thing, limit per minute, second look before it becomes a test case | "You have already judged this" | A1-T11 |
| R13 | Both hands in plaster; phone is operated by face gestures of Android | Each function is a button with a name and at least 44 px | Works; Approve still asks for the step-up | Device record, by a person |
| R14 | Customer's own app shows "approve" and calls our route with its token | No such right for clients; only our session is accepted | In their app: refused. On our page: the real card | A1-T07 |

**New tests**

| ID | Proves | Planted faults that must turn it red |
|---|---|---|
| A1-T01 | A covered or unfocused page never makes a button ready; focus starts the time anew | `hasFocus` left out; clock not set back |
| A1-T02 | Held key, key held since before, shortcut in the text box, with an open dialog, offline: no or one pause | `repeat` ignored; shortcut without modifier; an entry of class C in the table |
| A1-T03 | Every shown field changes `shown_sha256`; decision with an old one is refused; reject works | Each field left out once (loop over all fields of the form); card read before the lock |
| A1-T04 | Hostile, too large, unknown, old layouts | Unknown field let through; text field added; limit raised |
| A1-T05 | Theme: values, contrast light and dark | One pair missing; `url(` let through |
| A1-T06 | With 200 random valid layouts and themes the six protected parts are there, visible, on top, in fixed colours, at 320 px and wide | Frame drawn inside the layout; fixed colours taken out; number hidden at 0 |
| A1-T07 | Each route against each kind of caller; decisions only with our session | `approve` on the clients' list; bearer accepted |
| A1-T08 | Page "What was done" equals the rows; nothing of another company; no costs for security | Join without tenant; refused rows left out; missing reason invented |
| A1-T09 | "Needs you" equals the states in all roles; error is not "nothing" | One kind left out; own error swallowed |
| A1-T10 | Push texts from a closed list, no marks, limits, quiet hours over a change of day and zone | Goal name in the text; limit per device instead of person |
| A1-T11 | Feedback: closed forms, one voice, 409 for changed things, no right for the agent login | Free text field; `subject_sha256` from the app |
| A1-T12 | An excluded account gets no draft and no send, also if excluded after the approval | Only checked at the draft |

## 4. Work packages

"Now" = can be built today on its own branch, as new files or on the S06 branch, without S05; merged only after the gate before it (AGENTS.md). Exports, version, `app.py`, `capabilities.py`, `en.ts` and `router.ts` stay with their owners (S06 C4a, C6, C10a) and get a small patch, as S06 did in §18.2. No path below belongs to S05's B5 to B13, except where "after B10" stands.

| ID | What | Stage | Owns | Depends on | Tests | Now? |
|---|---|---|---|---|---|---|
| **I1** | G1: button rule with focus and held keys; correct S06:487, :566 | S06a | `apps/web/src/ui/AppButton.vue` (handed over from C2), `apps/web/tests/e2e/steady.spec.ts` | C2 | T01 | **Yes** |
| **I2** | Shortcuts and touch: one table, list, switch | S06a | `apps/web/src/keys/**`, `tests/unit/keys.test.ts`, `tests/e2e/keys.spec.ts` | I1 | T02 | **Yes** |
| **I3** | Contract `LayoutV1`, theme, limits, list of protected parts; 60 hostile examples | After S06a | `packages/contracts/src/revenueos_contracts/layout.py`, `packages/contracts/tests/test_layout.py` | – | T04, T05 | **Yes** |
| **I4** | Drawing a layout in the middle, theme, 3 ready layouts, plain view | After S06a, switched off until the question of §2.2 is answered | `apps/web/src/{layout,theme}/**`, `tests/unit/{layout,theme}.test.ts`, `tests/e2e/layout.spec.ts` | I3, C6 | T04 to T06 | **Yes**, on fixtures |
| **I5** | "What was done": a) form and pure assembly, b) route, c) page | a, c: after S06a; b: after S05 | a `contracts/…/work_record.py` and test; b `apps/api/src/revenueos_api/work_record.py` and tests; c `apps/web/src/record/**` | b: after B10 and C10a | T08 | **a and c yes**, b no |
| **I6** | "Needs you" and "What happened": a) forms and sentences, b) route, c) pages | As I5 | a `contracts/…/attention.py` and test; b `apps/api/src/revenueos_api/attention.py` and tests; c `apps/web/src/attention/**` | b: after B10; approvals from S07, replies from S08, each by that stage | T09 | **a and c yes**, b no |
| **I7** | Feedback: a) event form, reasons, b) table, route, c) buttons; "Do not use this account" in the same way | a, c now; b after S06b, before S07's E3, or in it | a `contracts/…/feedback.py` and test; b next free migration with the owner of `packages/persistence`, `apps/api/src/revenueos_api/feedback.py`; c `apps/web/src/feedback/**` | b: 0007; owner's review of the new rights | T11, T12 | **a and c yes**, b no |
| **I8** | Corrections to S07 before its code: `shown_sha256`, form of the card, reject, addresses, excluded accounts | S07 | Text for S07's author; built in E2, E3, E6, E10, E11 by their owners | – | T03, T12 | Text **yes**, code no |
| **I9** | Kinds of question in `GoalDraftAnswerV1`, and answers by code | S06b | Text for C4b; answers in I5, I6 | C4b | Rows for S06b's list | Text **yes**, code no |
| **I10** | Layout by words | After S06b | `packages/agents/src/revenueos_agents/prompts/layout*`, with B8's successor | I3, I4, C11 | T04, no business data in the context | No |
| **I11** | API description for clients, list of what clients may do, test page of a client | After S09 | `docs/contracts/openapi/**`, `packages/contracts/scripts/export_openapi.py` | S09a | T07 | No |
| **I12** | Push: `packages/notify/**`, `apps/web/src/push/**`, quiet hours | After S10a | As named | S10 staging, I6; owner | T10 | No |

Order: I1 → I2; I3 → I4; I5a, I6a, I7a beside them, then the pages on fixtures; I8 and I9 as text at once, because S07's and S06b's contracts are still open. **To hand over for QA these are needed:** I1, I5, I6, I7, I8. I2 to I4 are the owner's wish and hold nothing up.

## 5. Needs the owner or people

1. People: 2 testers with devices (Q-227) also for one-handed pause, planted wrong cards, face and eye control of the system, conflicts of shortcuts.
2. People: 10 persons for the approval trial (10 cards, 2 wrong).
3. Decision: arranging blocks and themes against UX:353. Until then switched off.
4. Decision: sum of a day for the own company (B:78 against Q-219).
5. Decision: rights for `feedback_entries` and excluded accounts in the database (review as for Q-225).
6. Legal: push to staff, services of browser makers as subprocessors; feedback as data about employees, its time limit; quiet hours at work.
7. Money: service for real devices, only if no people are found.
8. Who may set the look for a whole company.

## 6. The five most important points

1. **A real hole before any approval goes live: the 600 ms protection of our buttons runs also while another window lies on top.** S06 calls clickjacking solved; it is solved for frames only. Small correction, can start now (I1).
2. **An approval binds the message, but not the warnings and the evidence that the person saw.** The server must check a hash of the whole card inside the deciding transaction (I8), before S07's contract is written.
3. **Free design yes, inside a fixed frame:** themes and arrangements are data made of our blocks; safety bar, identity, waiting things, decisions and evidence are never part of a layout. Unlimited design only in an own client that can never approve.
4. **Gestures: touch and keyboard for the screen and for Pause, nothing else.** Stop is final and no shortcut. Camera signs not now: they would weaken the page policy, are uncertain, and the phone's own aids do the job without our seeing a picture.
5. **The facts to explain the agents are stored already, but no stage shows them,** and nobody owns "needs you", "what changed", daily costs, feedback and "do not use this account". Three questions that the blueprint promises an answer to (B:78, :79, :110) would reach QA empty. Forms and pages can start now (I5 to I7).

## Not checked

Nothing was tried in a browser: G1 rests on reading. MediaPipe in a browser (size, need for `wasm-unsafe-eval` by its own documents), W3C and thehackernews pages (not reachable from here), whether `Ctrl+.` is free, how Android and iOS show web push on a lock screen, what a covered window does to timers in each browser, the law on feedback and push for staff. The branch of S06 moves; the lines are of 2026-12-31. The other areas' files (A2 and up) were not there when this was written.

Sources: [approvals and fatigue](https://www.anthropic.com/engineering/claude-code-auto-mode) (F); summaries only (W): [DoubleClickjacking](https://thehackernews.com/2025/01/new-doubleclickjacking-exploit-bypasses.html), [WCAG 2.5.4](https://www.w3.org/WAI/WCAG22/Understanding/motion-actuation), [2.5.1](https://www.w3.org/WAI/WCAG22/Understanding/pointer-gestures), [2.1.4](https://www.w3.org/WAI/WCAG21/Understanding/character-key-shortcuts), [gesture recogniser](https://ai.google.dev/mediapipe/solutions/vision/gesture_recognizer), [model sizes](https://huggingface.co/qualcomm/MediaPipe-Hand-Gesture-Recognition), [HaGRID data and models](https://github.com/ai-forever/hagrid) and [HaGRIDv2](https://arxiv.org/abs/2412.01508v1) (which of the two the F1 value comes from: not checked), [WASM and page policy](https://lists.w3.org/Archives/Public/public-webappsec/2022May/0004.html), [Camera Switches](https://support.google.com/accessibility/android/answer/11150722), [Apple](https://apple.com/accessibility/mobility), [web push on iOS](https://webkit.org/?p=13878), [RFC 8030](https://www.rfc-editor.org/rfc/rfc8030), [RFC 8291](https://rfc-editor.org/rfc/rfc8291), [reasoning models](https://arxiv.org/abs/2505.05410), [sandbox](https://bugzilla.mozilla.org/show_bug.cgi?id=1522702).
