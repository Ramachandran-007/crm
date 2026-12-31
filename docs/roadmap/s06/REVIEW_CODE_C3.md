# Review of C3, the local sign-in process `revenueos-web`

Commit `87ef3e9`, branch `claude/s06-signin`, only `apps/web-server/**`, plus `c3-root-files.patch`. Reviewer: independent, not the author. Everything ran in my own copies (`s06/revc3/copy`, `s06/revc3/live`). Nothing was changed in the author's tree or in `/home/user/crm`.

**State after the second look at `fa6eefd` (end of this file): all nine findings are closed.** The text below describes `87ef3e9`.

**Verdict: the wall holds.** I found no way in from another machine, another origin or through the header names that the design lists. No token and no session ID in an answer or a log. **One blocker for the integration (C3-01):** the built app cannot sign in on this process. One medium finding (C3-02), the rest is low.

## What I ran

| What | Result |
|---|---|
| Author's tests in my copy, patch applied, one core, real PostgreSQL in a throwaway stack | 401 passed, 1 skipped (`test_start.py:243`, this machine has no IPv6 loopback, so **`::1` is BLOCKED, not passed**). No `revenueos-s06web-*` container left |
| `tests/ci/test_ci_test_parts.py`, `test_s03_source_checks.py`, `test_s04_source_checks.py` with the patch | 783 passed; `uv lock --check` clean |
| Own probes on a real socket (`revc3/probe.py`, `race.py`) | below |
| The built app of `d816904` in Chromium on this process, store in memory (`revc3/live.py`, `live.cjs`) | C3-01 |
| 18 own mutations, none from the author's list of 38 | see the last section |

## Findings

### C3-01, blocker for the integration: `conversation_enabled` is missing
`session.py:211-226` sends no `conversation_enabled`. The app needs it (`apps/web/src/api/draft.ts:37`, a required boolean), so the whole answer counts as unreadable. Seen in the browser on both host names: `POST /session` 200, then "The server gave an answer that this version cannot read. Reload the page." Nobody can sign in, and reloading does not help.
Cause: design §7.2 lists the fields without it, and C3 follows the design; the fake server of C5 sends it. With the field added (and `contract_version` 0.8.0) sign-in and sign-out worked and Chromium reported **no CSP violation**.
**Fix:** send `conversation_enabled: false`, add it to design §7.2, the README and `SESSION_FIELDS`. And one test that feeds a real C3 answer to the check of the app, or the two halves drift apart again.
Expected and not a finding: `GET /v1/goals` is 405 until C10a, and `contract_version` 0.6.0 makes the app ask for a reload until C4a.

### C3-02, medium: 1,000 sessions lock everybody out
997 sign-ins took **2.1 s**. After that every sign-in is 429 for 30 minutes, for every person and tenant. `Retry-After` says 2 seconds, which is not true. Somebody who signs out frees one place, and the next one who takes it closes the door again. A program that renews can hold it for 8 hours. A web page of another origin cannot do this; a local program or a long test run against one process can.
The limit is also not a limit: `len(...)` is checked before `await self._status(...)` (`session.py:188-192`). With the limit at 3, 50 sign-ins at once gave **50 sessions**.
**Fix:** at the limit drop the session that was used longest ago instead of refusing, and do the check and the insert together after the `await`.

### C3-03, low: other names of forwarding headers pass
Refused: `Forwarded`, `Via`, `X-Forwarded*`. Answered with 200: `X-Real-IP`, `CF-Connecting-IP`, `True-Client-IP`, `X-Client-IP`, `X-Original-Host`, `Cdn-Loop`, `Tailscale-User-Login`, `X_Forwarded_For`. This is inside the known risk R4: the common tunnels also send `X-Forwarded-For`, and `Host` must still fit. These names cost one line and have no honest use on loopback.

### C3-04, low: a refused act keeps the session alive
README and design §7.2 say that only an **accepted** request counts. `session.py:139` sets `used` before the route, the body and the API have decided. `POST /session/nothing` (404), `PUT /session/people` (405), `POST /session/renew` with a wrong body (422), `POST /v1/nothing` (404) and `HEAD /v1/goals/x` (405) all moved the end. The proofs are complete in each case, so it is no hole. Either count after an answer below 400, or change the sentence.

### C3-05, low: an error while the token is made leaves the wall
`authorization(...)` in `edge.py` runs outside both catch-alls, and `mint_token` reads the key file on **every** request. With the key file gone while the process runs, the answer was a plain `500 Internal Server Error` **without** the page headers, `no-store` and request ID. The server lived on and nothing secret came out. Read the key once at the start, or make the token inside the `try`.

### C3-06, low: `dist` itself may be a link
The README says a link stops the start. Links inside the folder do; if `apps/web/dist` **itself** is a link, `load` follows it and serves the target (`static.py:37-40`). Check `folder.is_symlink()` too.

### C3-07, low: a second cookie of the same name locks a person out
Cookies do not tell ports apart. A page on another local port can set `revenueos_session` with another `Path`. Then the browser sends two, `_signed_in` rightly takes neither, sign-in answers 200, and every request after it is 401, with no way out except deleting cookies. Belongs under "Known" in the README; the process could also name the cause in the log.

### C3-08, low: a body that comes later than the token lives
The token is made when the headers arrive, the API checks it after the body. A body 2 minutes later got 401, which the app reads as "session ended". The app gives up after 15 s, so this needs another client.

## Asked for, and in order

| Question | Result |
|---|---|
| Another machine | Only `127.0.0.1` or `::1`; names, `0.0.0.0`, `127.0.0.2` refused before anything is bound; `127.0.0.2` cannot connect |
| Another origin | `Origin` with port, `Sec-Fetch-Site`, JSON, app header; `null`, https, other port and other own name refused; no CORS header |
| Start refusals | Environment unset, empty, `staging`, ` local`; unknown `REVENUEOS_WEB_*`; arguments; unseeded tenant; unknown file; link **inside** the folder |
| Fixation | New ID at each sign-in; signing in while signed in is 403; an unknown cookie value is never adopted. Another local *program* can plant its own living cookie; that is the "Known" of the README |
| CSRF, sign-out, change of person | Holds; a copy of the cookie is dead after sign-out; the old `session_ref` gets 401 |
| Internal token | In no answer, header or log line, also not after errors. My search over all log lines: no cookie, CSRF token, `session_ref`, `Bearer` or `eyJ` |
| Header splitting, smuggling | The API is called in the same process, so nothing is parsed twice. Two `Content-Length`, a broken `Transfer-Encoding`, a space before the colon and a bare CR give 400. The body of a refused request is not read as a second request. `Content-Length` **and** `Transfer-Encoding` together are accepted (chunked counts); harmless without a proxy in front |
| Path tricks | 14 forms (`%76%31`, `%2f`, `..`, `//`, NUL, CR LF, absolute address): each is either our route with all proofs, or 404. No request reaches the file system |
| Option for phones | None. I read the source; the test that searches for one can fail |
| K6 | Author's test on a real database passes, and it covers both halves: killed while signed in, and killed between a pause and its answer |

## My mutations

| Rule broken | Result | First test |
|---|---|---|
| only x-forwarded-for by its full name | 24 red | `test_n6_47_forwarding_headers_are_refused` |
| token lives 15 minutes | **nothing red**, also with the database tests | — |
| body names the rule | 1 red | `test_no_token_and_no_session_id_in_an_answer_or_a_log` |
| no page headers on answers of the API | 2 red | `test_n6_24_every_answer_has_the_page_headers_once` |
| authorization refused only for Bearer | 8 red | `test_n6_27_a_request_with_its_own_authorization_is_refused` |
| /v1 by prefix | 2 red | `test_everything_else_is_not_found` |
| the session is asked before the host | 12 red | `test_n6_25_a_change_without_a_proof_changes_nothing` |
| session_ref is the start of the cookie | **nothing red**, also with the database tests | — |
| csrf token equals session_ref | 5 red | `test_a_session_does_not_print_its_secrets` |
| eight hours count from the last act | 2 red | `test_n6_48_acting_keeps_it_alive_for_eight_hours_and_no_longer` |
| the log holds the name of the session | 1 red | `test_no_token_and_no_session_id_in_an_answer_or_a_log` |
| sign-out keeps the cookie | 1 red | `test_signing_out_ends_it_for_a_copy_of_the_cookie_too` |
| status always active | 1 red | `test_n6_04_a_suspended_tenant_signs_in_and_gets_403_everywhere` |
| limit of sessions gone | 1 red | `test_the_number_of_sessions_has_a_limit_and_dead_ones_do_not_count` |
| any address opens the app | 21 red | `test_everything_else_is_not_found` |
| one more name for Host | 1 red | `test_where_it_listens` |
| server logs addresses | **nothing red**, also with the database tests | — |
| a wrong setting is told with its value | 2 red | `test_n6_28_the_command_refuses_with_one_line` |

15 of 18 turned tests red. `access_log=True` is harmless: I started a server with the log configuration of the API and `access_log=True`, and no address was logged, so a second net holds. The other two rules have no test that can fail. **C3-09, low:** a token lifetime of 900 s instead of 60 s (the README promises "at most 60 seconds"), and a `session_ref` that **is the first 32 characters of the cookie** (the README promises a value without any right; script would then read three quarters of the secret). The code is right in both; one assertion each closes it.

## Not checked
- The four probes for limit, folder link, key file and slow body used the store in memory, not PostgreSQL.
- `::1` on a real socket (no IPv6 here). Safari and Firefox. A real tunnel.
- What the two together do on a real database: the goal list does not exist before C10a.
- The hosted CI jobs; I ran the changed checks on this machine only.

## Second look: `fa6eefd`

I read the whole change and ran it in a fresh copy (`s06/revc3/new`) with the root patch and the app of `90ed8bf`.

| What | Result |
|---|---|
| Suite, with the database tests on their own throwaway stack | 478 passed, 1 skipped (`::1`, still BLOCKED). The new test that reads real answers with the app's `draft.ts` ran here and passed |
| 12 new mutations (`revc3/mut2.py`), among them my two survivors | all 12 red |

| Finding | Now |
|---|---|
| C3-01 | Closed. The field stays out by the coordinator's decision, and the app reads a missing one as false. In Chromium, with the app built from the new `draft.ts`, sign-in and sign-out worked on both host names, without a CSP violation |
| C3-02 | Closed. Limit 3 and 50 sign-ins at once: 5 accepted, 45 times 429, **3 sessions**. When it is full, nobody is locked out any more |
| C3-03 | Closed for all names I gave. `X-ProxyUser-Ip`, which my probe also tried, still passes; a list can never be complete, and `Host` stays the real wall |
| C3-04 | Closed. None of the five refused acts moves the end |
| C3-05 | Closed. 500 with the page headers, `no-store` and a request ID |
| C3-06 | Closed. `startup_refused:app_file:dist` |
| C3-07, C3-08 | Under "Known", as agreed. With two cookies, sign-in is now refused too, which is more honest than 200 before |
| C3-09 | Closed, both rules red |

**One sentence for the README (low, by reading, not run):** a local program that signs in 5 times a second fills the 1,000 places in about 200 seconds. After that each sign-in ends the session unused for longest among those without a command, so it can also **sign out a person who only reads**. "Known" only says that it can hold up sign-ins.
