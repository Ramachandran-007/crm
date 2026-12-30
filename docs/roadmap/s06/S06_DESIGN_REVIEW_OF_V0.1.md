# Independent review of the S06 design (draft v0.1)

| Field | Value |
|---|---|
| Date | 2026-12-30 |
| Reviewed | `S06_PWA_DESIGN.md` (729 lines, in full), `S06_DECISIONS.md` |
| Against | Master blueprint v2, `docs/product/UX_CONTRACT.md` (UX), `docs/security/*`, code at HEAD `0cc604e` |
| Changed in the repository | Nothing |

**Marks.** **T** = I ran it: Vue 3.5.48 in the installed Chrome 158.0.8127.88 under the exact policy of §8.2, or the real `decide_goal_command`. Only Chrome; Firefox and Safari were not tested. **R** = read in code or text. **M** = from memory, not checked. Scripts: `s06/revprobe/`.

## 1. Result

The design is careful and mostly honest about what S06 cannot prove. The base is right: the server owns the truth, text is never a command, nothing private stays on the device.

- **C1, C2, C5, C6, C7: go on**, with the changes of section 2. F6-01, F6-02, F6-05 and F6-06 first, because they shape the frame.
- **C3 (sign-in): not before F6-06 to F6-09 are in the text.**
- **C4, C9, C10, C11: not before F6-04, F6-10 to F6-13 are answered.**
- **The local sign-in is acceptable as an idea.** As written it cannot be reached directly from another machine or used by another website. Open: a tunnel on the same computer, and the sign-in request itself has no rule.

## 2. Findings

### High

**F6-01. Trusted Types with Vue's own policy name protect nothing against `v-html`. T.** §8.2. Vue's policy `vue` passes every text through. With `trusted-types vue <own>`, `<img onerror>` and `<form><button>Approve</button></form>` were put into the page through `innerHTML`. The script did not run (`script-src`), but the forged button is there.
Without `vue` in the list, Chrome refuses `v-html`. Vue's static HTML blocks then fail too. **Change:** list only the own name, switch off static hoisting/stringifying in the compiler options, prove it with the built app.

**F6-02. The service worker cannot be registered as designed. T.** `register("/sw.js")` is refused: it needs a `TrustedScriptURL`. With one own policy that lets only `/sw.js` through, it works. So the list has exactly one name.

**F6-03. An old proposal can still be confirmed after the person corrected it. R.** §4.3: the next message "makes a new proposal and closes the old one". Until the new one is written (up to 60 s, or for ever if the reader is down), the old card with 25 accounts can be started although the person has written "make it 10". **Change:** the card locks as soon as a newer message of the person is unread, and A8 refuses in the same transaction. New negative case, new race test.

**F6-04. A second device does not see what happened to a card. R.** `messages` is insert-only with "card as closed JSON" (§5), and the app polls `?after=seq`. When a proposal is confirmed, dismissed, replaced or expired, no new message appears, so device A keeps showing "Start this goal". That is the "cross-device resume" of the exit. **Change:** write a system message in the same transaction for each change (WF-01 asks for a "conversation acknowledgment" anyway), and read the state of a card from `goal_proposals`, not from the stored JSON. The card should be built from the stored spec at read time, so that card and goal cannot differ.

### Medium

**F6-05. Headers are tested too late. T.** Static `style="…"` in HTML blocks is ignored and `data:` images are blocked (Vite inlines small files by default, M; set `assetsInlineLimit: 0`). `:style` works. The fake server must send §8.2 with the **built** app, and every `securitypolicyviolation` must fail the test. Playwright's `waitForFunction("text")` failed under this policy: use functions or locators, do not loosen the policy.

**F6-06. "A tab that sees another session ID in an answer" puts the secret into script.** §7 against §8.4. **Change:** a separate random `session_ref` without any right. The app sends it with **every** request, and the server refuses a mismatch. Then data of tenant B never reaches a tab of tenant A, and `BroadcastChannel` is not needed.

**F6-07. The sign-in request has no rule.** §8.3 asks every change for a session cookie and a CSRF token. `POST /session` has neither yet. Another website could then try to sign the browser in as a person of its choice. **Change:** for `POST /session`: exact `Origin`, `Sec-Fetch-Site: same-origin` if present, JSON type, a header of our own; a new session ID each time; refused while signed in.

**F6-08. A tunnel on the same computer gets past "loopback only".** The start check sees 127.0.0.1, and some tunnels rewrite `Host` (M). **Change:** refuse every request with `Forwarded`, `X-Forwarded-*` or `Via`, keep `proxy_headers=False` as in `api/cli.py:94`. Also, Q-219 (c), the iPhone hour, needs exactly what the start check forbids. It must never become a setting of `revenueos-web`; if the owner allows it, a separate throwaway program that is not merged.

**F6-09. Polling keeps the session alive for ever.** "30 minutes without use", but the page asks every 2 to 15 s. **Change:** only actions of the person count as use. Polling must not extend, and the 8 hours stay.

**F6-10. Pause on a blocked goal is a dead end. T.** `pause` from `blocked` is accepted; `resume` is then refused (`interrupted_status_not_resumable`). Same for `awaiting_approval`. Only stop is left. So "Pause all" (Q-33) would push blocked goals into it. **Change:** "Pause all" skips them; Pause on a blocked goal says so or is not offered; a paused goal without `resume` gets its own sentence.

**F6-11. The text of the goal is not defined.** `GoalCreateV1.intent` has at most 2,000 characters (`goals.py:147`), one message has 2,000, and there can be several rounds. Which text becomes the intent? Proposal: the messages of the round, joined, at most 2,000 in total, else ask for a shorter text. A quote must also name its message.

**F6-12. One person can use up the chat of a whole tenant in five minutes.** 48 calls a day per tenant (computed: 20,000 / 410), 10 messages a minute per person. Every "yes" costs a call, and it also counts against the tenant's day. **Change:** at most one reading per conversation at a time that takes all unread messages, and a share per person.

**F6-13. Error answers that the ratified form does not have. R.** "409 with the goal ID" (§4.4): `details` is null for every code except 422 (`errors.py:224-228`). The app must read the proposal again. "400" (N6-26, N6-27): there is no 400 code in `ErrorCode`. Also a deadline that has passed is reported as `proposal_closed`; the person needs the true reason.

**F6-14. Screen texts without data behind them. R.** `GoalCommandResultV1` has five fields: nothing for "One call was already running", nothing for "It goes on with task 2". The reason of a refused resume is "never sent to the client" (`commands.py`). `reason_code` is required for each command and the design never says which one: proposal `operator_request`; for `security_compliance` `safety_stop` (`CAPABILITY_POLICY.md:91`).

**F6-15. Old answers can overwrite new ones.** With polling, a slow "Working" can arrive after "Paused". UX §4 rule 5 demands a version check; the design has none. **Change:** per goal, drop answers with a lower `row_version`.

**F6-16. Top bar without a scope.** `[Pause] [Stop]  2 goals active` does not say which goal. UX §3 R2 demands the label. Stop cannot be undone: one named goal only.

**F6-17. Blueprint points that are missing and not named.** See section 3.

### Low

- **F6-18.** One draft survives the wrong person: the session of A expires, B signs in in the same tab, A's draft stays in `sessionStorage`. Delete foreign keys at each sign-in.
- **F6-19.** Offline must not come from `navigator.onLine` alone. The server is on the same computer; without Wi-Fi, Pause and Stop would be switched off although they work.
- **F6-20.** "A lost answer is repeated" must mean: the person presses Retry (UX §5.1, N6-30). One `Idempotency-Key` per message or proposal, not per click.
- **F6-21.** "Bidirectional control signs are refused" is only partly true: `_base.py:44` has U+202A–202E and U+2066–2069, not U+200E, U+200F, U+061C or zero-width characters. Use `dir="auto"` and `unicode-bidi: isolate` for every foreign text.
- **F6-22.** The "30 small requests a minute" are about 90 with conversation, goal list and one open goal.
- **F6-23.** N6-17 (role taken away meanwhile) cannot be tested: roles come from the fixed list of test persons. Mark as S09.
- **F6-24.** S06-SEC-17 ("`allowed_commands` equals what the route does") fails for `paused_budget`, because resume also depends on the money left. Define it as "without the money check".
- **F6-25.** Chats are private, but the goal's text will be visible to everybody with `goal.read`. The proposal card should say so.
- **F6-26.** `vue-router` 5.7.7 has 7 direct dependencies, among them `unplugin` and `@vue/devtools-api`; 4.6.5 has one. "Only two packages ship" must be checked in the built files.
- **F6-27. Number clash:** S05 v0.2 uses **Q-215** (trust score), S06 uses Q-215 for the reader. Move one before anything is registered.

## 3. Blueprint coverage

| Requirement | State | Named by the draft? |
|---|---|---|
| Responsive chat, text fallback, accessibility | Met | – |
| Streaming | Polling | Yes, Q-226 |
| Authenticated approval cards | On fixtures only | Yes, Q-220 |
| Voice, exit criterion, iPhone, HTTPS | Narrowed | Yes |
| Cross-device resume | Only after F6-04 | No |
| §10.4 answer envelope (`human_summary`, `confidence_display`, `evidence_ids`, `server_state_version`) | Replaced by keys and values. Reasonable, but **a departure** | **No** |
| §1.2 commands: "What are my agents doing?", "What did you spend yesterday?", "Why did the agent not …?"; §1.4 "what changed?" | Only `status`, answered with buttons | **No** |
| §1.2 one workspace, no dashboard | Sheets for goals, plan, costs | In §11 and Q-230, missing in §19 |
| §1.3 echo and noise handling, language choice for voice | Missing | **No** |
| Intent Interpreter: a specified agent (blueprint line 324, `CAPABILITY_POLICY.md:172`, `THREAT_MODEL.md:303`, SEC-027) | Built under another name | **No**, see below |
| UX §3 R5 active work strip; §5.5 progress card | Partly | **No** |

**One wrong claim (§3.1, §19):** "A search for `GoalDraft` and `intent contract` … finds only one remark". `GoalDraft` stands in the blueprint, the capability policy, the threat model and SEC-027. There is no **contract** for it, that part is right. But its limits are ruled: no tool, never `goal.create` on its own. Use the name `GoalDraft` or say why not, and widen SEC-027.

## 4. Safety questions

| Question | Answer |
|---|---|
| Sign-in reached from another machine? | Not directly (loopback check, new). Through a tunnel or a forwarded port: **possible**, F6-08 |
| From another website? | Changes: no, by exact `Origin` and token. Foreign name pointing to 127.0.0.1: no, by the `Host` list. The sign-in itself: **no rule yet**, F6-07 |
| From another program on the same computer? | Yes, and the strip says so. **T:** a server on another port of `localhost` received the session cookie, although `HttpOnly` and `SameSite=Strict`; a POST from there arrives with cookie and `Sec-Fetch-Site: same-site`. So the author's claim about ports is right, and `Origin` must be compared with the port |
| Started outside local/test? | No: unset means production, and the existing guard refuses. A second barrier exists that the design does not use: the private test key is not in built packages (`apps/api/pyproject.toml`, `exclude`). Say so, call the whole `assert_profile_safety()`, and do not ship `apps/web-server` as a package |
| XSS from model text | Good: no model text reaches the screen in S06. After F6-01 the browser enforces it |
| CSRF | Good, except F6-07 |
| CSP | Good, except F6-01, F6-02 |
| Service worker, private data | Good. It never answers for `/v1` or `/session` |
| Stale or repeated confirmation | Repeated: good (row lock, unique `goal_id`; by reading). Stale: F6-03, F6-04 |
| Tenant switch | Good after F6-06, F6-18 |

## 5. Claims about existing code

More than 30 references opened at HEAD; right, except the search above. Among them: `app.py:312-314, 377-379, 451, 456, 465, 525, 624, 651, 676`; `tokens.py:265-274`; `config.py:117, 119, 124`; `store.py:140, 820-839`; `goals.py:224-235`; `commands.py:125-155`; `event_page.py:200-213, 246-270`; `errors.py:45, 217-240`; `approvals.py:83-112`; `spend_caps.py:75, 77`; `events.py:300, 332`; `agent_answers.py:135-149`; `0005:101-124, 444-452`; `0001:82`; `CAPABILITY_POLICY.md:52, 93, 155, 201`; `infra/local/README.md:390`; `FROZEN.toml:175-179`.

- "Polling works today without a change": right by reading. The event read takes no row lock.
- `docs/roadmap/*` is on the disk but **not in the commit** that the draft names as its base.

## 6. Too complicated

1. **`MiniMarkdown`: drop.** No model text is shown in S06, so nothing uses it.
2. **`BroadcastChannel`: drop**, once F6-06 is in.
3. **Approval card:** one component with fixtures and a build test that the real app cannot show it. No more states than §8.7.
4. **`vue-router`:** six addresses; version 4 or a few lines of our own.
5. **The reading path (C11) is the largest risk (R1).** I agree with the agent process and not the code reader, because the blueprint specifies the Intent Interpreter as an agent. But split the stage: **first** screens, commands, plan, costs and session (A1 to A4, C3, C6), **then** conversation and reading (A5 to A8, C7, C9, C11). The first half does not depend on S05's tables and can be shown with goals made by `POST /v1/goals` in the demo script.

## 7. Not checked

- Nothing of S06 was built or run except the small probes above. No test, build or gate of the project was run.
- Firefox, Safari, iOS, real microphones, `MediaRecorder`, USB forwarding, installed app.
- The Vue compiler option of F6-01 was not run; only its effect is known (static blocks fail without the `vue` policy).
- `apps/web` in the build worktree: not looked at.
- Full package tree, licences, W and B marks of the draft, legal text.
