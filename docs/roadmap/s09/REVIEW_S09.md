# Revenue OS: security review of the S09 design (draft v0.1)

- **Date:** 2026-12-31. **Reviewer:** the independent security reviewer (not the author, not a builder).
- **Reviewed:** `S09_IDENTITY_DESIGN.md` v0.1, sha256 `fd7cbf54b603f5928e4ff1239b47fda51390da0ce86a820e06ff1116f0bc5508`, 53056 bytes; `S09_DECISIONS.md` v0.1, sha256 `d68175fad5afb2b8feeaa46ab4f0244b7edc9694cd848cf4be9e1f4ccfa44028`, 11914 bytes. Both hashes were compared before this review was written.
- **Status:** a draft review of a draft design. It is not issued, decides no owner question and changes no other file.
- **Code read at `4007ba7`:** `apps/api/src/revenueos_api/tokens.py`, `capabilities.py`, `packages/persistence/.../effect_guard.py`, migration `0003_s02_events.py` (`domain_events`), `packages/contracts/.../events.py`, `apps/workers/.../consumer.py` (workflow start), `infra/local/db/init/10-roles-and-databases.sh` (default privileges). I read the S07 design only for D1, D2, the test step-up and its lock order.

## 0. What was run, and what was not

**Run:** PostgreSQL probes on a throwaway container of my own (`s03review-s09probe`, image `mirror.gcr.io/library/postgres:17.12-bookworm`, 2 cores). The container is removed. Files are in `scratchpad/s03review/s09probe/`: `schema.sql` (cf7af94e…), `schema2.sql` (a7fa4adc…), `probe.sh` (f5074897…), `probe2.sh` (2ad0f1af…), `probe_all.out` (7e7f7c39…). Results, as printed:

| Probe | Set-up | Result |
|---|---|---|
| P1 | A trigger without owner rights checks `step_ups`; the inserting role has no SELECT on `step_ups` | `ERROR 42501`. With SELECT granted: the row goes in |
| P2 | Two transactions at once use one step-up. The "used before?" check is in the trigger only | **Both commit; 2 rows stored** |
| P2b | The same, with `UNIQUE (step_up_id)` on the consuming table | One commits, the other gets `23505`; 1 row stored |
| P3b | The effect locks the `users` row `FOR SHARE` and reads the roles **in the same statement**, while a role end commits | **Returns the ended role** (`business_owner`), although the end is committed |
| P3 (second half) | Lock `users` in one statement, read roles in a **second** statement | `roles=none`: correct |
| P4 | Two supervisors end each other's role at once; the trigger counts the other supervisors | **Both succeed; 0 supervisors left** |
| P4b | The same, but each first locks every supervisor's `users` row `FOR UPDATE` in ID order | First succeeds, second `42501`; 1 supervisor left |
| P5 | A new role and a new function, no default privileges | EXECUTE is granted to PUBLIC. The repo's init script already revokes it for functions of the owner role (lines 65 to 70), so this is a note only |

Two of my first probe lines were faulty (the first UNIQUE test reused a step-up that was already used; the first "one statement" test used GROUP BY with FOR SHARE, which PostgreSQL refuses with `0A000`). Both are in `probe_all.out`, and P2b and P3b are the corrected runs.

**Not run:** no browser, no flow, no cookie behaviour, no TLS, no token checking. RLS was not part of these probes; that a FOR SHARE lock needs an UPDATE right on a column, and that a wrong tenant context gives 0 rows, comes from my S05 lock probe (`s03review/lockprobe/probe.out`, 36a498e9…).

**Standards: not checked.** The network refuses `openid.net`, `www.rfc-editor.org` and `datatracker.ietf.org` (HTTP 403 from the session proxy, for all eight addresses tried). So I could not check OpenID Connect Core, RFC 6749, RFC 7636 (PKCE), RFC 9700 (OAuth security BCP), RFC 9207 (`iss` in the authorization response), RFC 8414 or RFC 8725 (JWT BCP). Every remark below about these is marked **(unchecked)**, is my general knowledge and is a question for F4 to check against the text, not a quotation. The design says the same of itself (§19).

## 1. Verdict

**The design is sound in its main choices, and I recommend it go on, after a revision v0.2 that closes findings 1 to 4 before the S09 security test list is written.** None of the findings needs an owner decision to fix; three touch owner questions that stay open (Q-293, Q-299, Q-300, Q-315), and I decide none of them.

What is strong: roles and tenant never come from a token (rule 1); one connection, one tenant; no token in the browser; no discovery document and no address from outside, so the SSRF input surface is close to nothing; isolation tested from the live catalogue, each suite with a planted fault; "no period, no deletion"; the CHECKs `data_kind = 'synthetic'`, `basis = 'test'`, `environment = 'test'`; the honest limits of §4.2, §9.3 and §9.4; and above all §12: **the exit asks for an independent test, our own runs and this review cannot give it, and S09-SEC-21 stays BLOCKED until an outside person has tested.** I agree fully. This review is a second reader, not that test.

| Severity | Count | Findings |
|---|---|---|
| High | 3 | 1, 2, 4 |
| Medium | 7 | 3, 5, 6, 7, 8, 9, 10 |
| Low | 9 | 11 to 19 |
| Note | 4 | 20 to 23 |

## 2. Findings

### Finding 1 (High): trigger I1 cannot be built with the rights of §4.2

- **Where:** §4.1 I1; §4.2 rows `revenueos_approver` ("Not: Sessions, step-ups"), `revenueos_app` ("Create or read a session or step-up": not), and "No function with owner rights".
- **Failure case:** I1 must read `step_ups` and `sessions` ("living session") when an approval, a resume, a role grant or an export is inserted. A trigger without owner rights runs with the rights of the inserting role. P1: that role gets `42501`. So as written, no step-up act can succeed. The builder must then pick something, and the easy picks are the dangerous ones: a broad SELECT on `sessions` (whose hash columns name live sessions), or an owner-rights function without a fixed `search_path`. Also, the resume of a goal (D-35) is a goal command; it is written by `revenueos_app`, which by §4.2 may not read a step-up at all.
- **Correction:** A table in the design: *act → which login writes the act row → which table carries `step_up_id` → which columns of `step_ups` and `sessions` that login may read.* Recommended form, in line with "no owner-rights function": a column-limited SELECT for exactly those logins on `step_ups (id, tenant_id, session_id, user_id, act, object_id, object_hash, acr, auth_time, created_at, expires_at)` and on `sessions (id, tenant_id, user_id, expires_at, ended_at)`, both under the tenant policy. Never `session_hash`. If an owner-rights function is chosen instead, it needs its own NOLOGIN owner, `SET search_path` fixed, EXECUTE revoked from PUBLIC, and an entry in Q-293. A test of S09-SEC-11 then compares these grants with the catalogue.

### Finding 2 (High): a step-up attempt has nothing that binds it to the act, and the callback would replace the session

- **Where:** §4.1 `sign_in_attempts` (columns: hashes of `state`, `nonce`, cookie; connection; purpose; return path); §5.2 step 4; §6 step 3 ("Callback as in §5.2, and also …").
- **Failure case:** For a step-up, the callback must know which session, act, object and object hash this attempt was for. The attempt row has no such columns, so the values would have to come from the callback request or from the cookie, which an attacker controls. Second: §5.2 step 4 "end the old session of this browser; new session" runs at every callback. For a step-up, that ends the very session that the step-up must name, so either I1's "living session" check fails, or the step-up binds to a session the callback has just made. Then a successful sign-in at the provider is all it takes to make a session *and* a fresh step-up at once.
- **Correction:** `sign_in_attempts` gets `session_id`, `act`, `object_id`, `object_hash`, with a CHECK: all four are set exactly when `purpose = 'step_up'`. At `POST /session/step-up` the server fills them itself (it already reads the hash itself, §6 step 1). The callback for `step_up`: takes these values only from the attempt; requires that the request's session cookie hashes to that `session_id` and that the session is alive; requires the same **connection** and subject (not subject alone, because a subject is unique only per connection); **creates no session and ends none**, except the refusal case "another person". Add N9 cases: step-up callback with another session's cookie; with no session; step-up attempt with `purpose = 'sign_in'` values.

### Finding 3 (Medium): "used once" must be a unique constraint, not a check

- **Where:** §4.1 I1 "not used before"; `governance_log.step_up_id UNIQUE`; N9-20 "used twice".
- **Failure case:** P2: when the trigger looks for an earlier use, two transactions that use the same step-up at the same time both see none and both commit. Also, if the row "step-up given" in `governance_log` (§9.1) carries the `step_up_id`, the UNIQUE there makes the real act's log row fail; if it does not, the UNIQUE on `governance_log` is the only thing that makes use one-time, and then every step-up act must write exactly one log row, which nothing checks.
- **Correction:** Each table that consumes a step-up has `step_up_id` NOT NULL (for the acts that need one) with a **UNIQUE** constraint (P2b: one commit, the other `23505`), and a CHECK or FK that ties its act to `step_ups.act`. Or one table `step_up_uses (step_up_id PRIMARY KEY, act, row_id)` written in the act's transaction, with an FK from each act row. "Step-up given" rows in `governance_log` then carry the ID in another column. N9-20 "used twice" becomes a race test with a barrier (it is in §11 already; mark it EXIT in the list).

### Finding 4 (High): rights at the effect are right only if the roles are read in a second statement, and the ender's lock is not bound by the database

- **Where:** §7 "takes the maker's `users` row with a share lock and reads the roles after it; ending a role takes the row exclusively"; S09-SEC-04 (EXIT); Design S04 §23 no. 5.
- **Failure case 1:** P3b: if the lock and the role read are one statement (a join with `FOR SHARE OF u`), PostgreSQL waits for the ender, then re-checks only the locked `users` row and keeps the role rows of its old snapshot. **It returned the ended role.** That is exactly the hole that §7 closes, and it would pass any test without a barrier. `effect_guard.py` today does it right for the goal and the tenant (`_AFTER_LOCKS_SQL`, "a statement of its own, after both locks"); the design should say the same in those words.
- **Failure case 2:** Inserting into `user_role_ends` takes a key lock on `user_roles`, not on `users`. If the code that ends a role forgets the exclusive lock on `users`, the end does not wait for a running effect: the supervisor sees "removed" while a send that read the old roles still goes out.
- **Correction:** (a) §7: "the roles are read in a statement of their own, after the `users` lock", for maker and approver, and the S09 list gets a planted fault that merges the two statements (it must turn red under a barrier). (b) The exclusive lock is taken by the database: a trigger on `user_role_ends` (and on ending a user) locks the `users` row `FOR UPDATE` itself. (c) The effect locks maker and approver in ID order (the design says "users by ID"; keep it). P3 second half shows that the two-statement form is correct.

### Finding 5 (Medium): the "last supervisor" rule fails when two supervisors end each other

- **Where:** §4.1 I2; §11 "two supervisors end each other's role"; N9-24.
- **Failure case:** P4: a trigger that counts the other living supervisors lets both ends commit at once; 0 supervisors are left. The tenant then has nobody who may give a role, release a stop or resume (only an operator command can help).
- **Correction:** The I2 trigger first locks the `users` rows of all living supervisors of the tenant `FOR UPDATE` in ID order and counts after that, in a second statement (P4b: 1 left, the second end refused). An alternative is an advisory lock per tenant in its own namespace (not 5001). Do **not** lock the `tenants` row exclusively: every effect holds it `FOR SHARE`. The race test becomes EXIT in S09-SEC-06.

### Finding 6 (Medium): a retention rule can be set or shortened without step-up and applies at once to the past

- **Where:** §9.2 "By period", `retention_rules` (insert only, newest counts); §6 table of step-up acts (no row for rules); §4.2 approver may INSERT `retention_rules`; Q-299 names who gives roles and exports, not rules.
- **Failure case:** One stolen session of a person with the right writes `keep_days = 0` for `contact`. The next daily step makes orders for every ended goal, I3 finds a rule and an expired time, and the clean-up erases the content of that class for the tenant. No step-up, no second look, no delay. With synthetic data the harm is small, but this is the mechanism that S10 and later will carry.
- **Correction:** (a) "Set a retention rule" is a step-up act, with a named role (the owner decides which, as for Q-299; my safe default: security, not the business owner). (b) `keep_days` CHECK greater than 0. (c) A rule that is shorter than the one before takes effect only for orders planned after a fixed wait (for example the next day), shown on the screen, and the monitor reports it. (d) N9-50 gets "rule shortened, then the daily step" and "rule set without step-up".

### Finding 7 (Medium): the lock order is not one list yet

- **Where:** §7 "goal, tenant, platform, then *users by ID*, then as agreed between S07 and S08"; S07 §8 point 5 "goal, tenant (shared), platform (shared), tenant-day, month, action, connector, gates by hash, then S08's own"; S05's identity lock `pg_advisory_xact_lock(5001, h)`; `effect_guard.py` (goal `FOR UPDATE`, then tenant `FOR SHARE`).
- **Failure case:** "After platform" and S07's "tenant-day, month" after platform give two places for `users`. The S05 advisory lock has no place at all. A deadlock is not a breach (PostgreSQL ends one side), but under load it turns effects into retries and refusals, and a retry loop that is not bounded is a hold-up. More important: §7 says the goal "becomes `blocked`". If the transaction that ends a role also blocks the maker's goals, it holds `users` exclusively and then takes goal locks: the reverse order, a real deadlock with every running effect of that person.
- **Correction:** One numbered list for S04 to S09 in one place (an ADR row), with the S05 advisory lock in it. Two rules in words: (1) a transaction that holds a `users` row exclusively takes no lock of the list after it, so the role end does not touch goals; the goal is blocked by the effect path when it finds no right (as §7 implies), or by a later sweep that starts at the goal; (2) the clean-up erases a user's name in its own transaction, never together with that user's goals. S07 and S08 confirm the place (§17 asks for it already).

### Finding 8 (Medium): `revenueos-api` keeps a second sign-in path whose roles come from the token

- **Where:** §3 row 1 ("Stays for `revenueos-api` in `local` and `test`"); rule 1; §7; S09-SEC-19 ("suites of S01 to S08 still pass").
- **Failure case:** In `local` and `test`, the synthetic token names tenant and roles itself. After S09 there are two paths with different rules: in one the database says what somebody may do, in the other the token does. §7 then blocks every goal whose maker (a synthetic `sub`) is not in `users`, so either the old suites go red, or someone "fixes" it by letting unknown makers through, which §4.3 forbids. The isolation suites and the outside tester must also know which path they test.
- **Correction:** Say which of two forms holds: (a) the synthetic path also reads roles from `user_roles` and refuses a token whose roles are not a subset of them, and the seed has `users` rows for all synthetic subjects; or (b) the synthetic path is a test tool that the exit claim does not cover, it is off in the build the outside tester gets, and the start check proves that. My safe default is (a). Either way N9-16 gets the synthetic case.

### Finding 9 (Medium): with two parts, the outside test must also cover S09b

- **Where:** §16 "If it must be smaller"; Q-315; §12.
- **Failure case:** If S09a is tested from outside and gated, and S09b then adds routes for exports, requests and rules, the new routes, the file download and the clean-up role go into the product without any independent test, while the stage row says "independent … tests pass".
- **Correction:** Either the blueprint exit is claimed only at the S09b gate, or the S09b gate also needs the outside person's re-test of the new routes, files and roles (isolation and injection at least). Also: put the cheap parts of §9 into S09a, because they guard against debt from the start: the erasure catalogue check ("a new column without a class stops the build") and rule 10 ("no record table holds a content column"). The split itself I support; whether to split is the owner's (Q-315).

### Finding 10 (Medium): the time rule for the ID token is wrong for an ordinary sign-in

- **Where:** §5.2 step 3: "`exp`, `iat`, `auth_time` with at most 60 s difference to database time".
- **Failure case:** At an ordinary sign-in, `auth_time` is when the person last signed in at the provider, which can be hours ago (single sign-on). Read literally, every such sign-in is refused, or the builder sends `max_age=0` on every sign-in, which teaches people to sign in again and again and so makes phishing easier. Read loosely ("skew"), the rule says nothing about `exp` in the past.
- **Correction:** Write inequalities as `tokens.py` does: `now ≤ exp + S`; `iat ≤ now + S`; `exp − iat ≤` a maximum; `auth_time ≤ now + S`; for a sign-in, optionally `now − auth_time ≤` a stated maximum; for a step-up, `auth_time ≥ attempt.created_at − S` (§6 step 3 has this already). `S` = 60 s. Check against OpenID Connect Core (unchecked) whether `auth_time` is then required in the token (my recollection: it is, when `max_age` is sent).

### Finding 11 (Low): conditions for the own token checker (Q-305)

- **My view on Q-305:** extending our checker is acceptable. The checker in `tokens.py` is narrow and strict in exactly the places where libraries are usually loose (members of the header, strict JSON, canonical base64url, no key from the token). The danger of the own path lies in new parts, and they must be named:
  1. **The algorithm comes from the connection row, not from the header.** One algorithm per connection; the header's `alg` must be equal to it. Then RS256 against ES256 confusion cannot happen.
  2. **The key from the key set must fit:** `kty` RSA for RS256, `kty` EC with `crv` P-256 for ES256; if the key names `alg` or `use`, they must fit (`sig`). A key that does not fit is not a candidate. Two keys with one `kid`: refuse.
  3. **ES256 signatures are 64 bytes `r‖s`** (unchecked, RFC 7518), while the `cryptography` library checks a DER form. The conversion must refuse any other length and must not accept a DER signature in the token.
  4. RSA: PKCS#1 v1.5 with SHA-256 only; modulus at least 2048 bits; a small fixed set of exponents.
  5. Published test vectors: name the set (for example the Wycheproof sets for ECDSA P-256 and RSA PKCS#1 v1.5, if they can be fetched; I could not check) and pin its hash.
- **If a library is chosen instead,** the same five points apply as its settings, and our strict pre-check of the header stays in front of it. The choice is the owner's.

### Finding 12 (Low): use up the attempt before the code exchange

- **Where:** §5.2 step 1 and step 4 ("One transaction: use up the attempt …").
- **Failure case:** Two callbacks with one `state` both pass step 1, both send the code to the provider. A good provider refuses the second; a weak one (or the fake in a kind mode) does not. Then two sessions race in step 4.
- **Correction:** Step 1 is `UPDATE … SET used_at = now() WHERE id = … AND used_at IS NULL AND expires_at > now() RETURNING …`; zero rows ends the callback. K1 stays as written. Add N9-02 "two callbacks at once" as a race test.

### Finding 13 (Low): require `iss` in the answer where the provider sends it, and only the query form

- **Where:** §5.2 step 1 "If the answer names an `iss`, it must fit."
- **Assessment:** Because the attempt decides the connection and the code goes only to that connection's fixed token address, the classic mix-up (our code sent to the wrong provider) is already closed. Still, "if present" lets an attacker strip it.
- **Correction:** A flag in the connection row "provider sends `iss` in the answer" (RFC 9207, unchecked); when set, `iss` is required. Also: only the query form of the answer is accepted (`response_mode` query, no form post): a `Lax` cookie is not sent on a cross-site POST (unchecked across browsers), so a form post would fail or tempt someone to loosen the cookie.

### Finding 14 (Low): where the PKCE secret and the HMAC secret live

- **Where:** §4.1 "hash of the PKCE secret's cookie"; §5.4 "`session_ref` and the CSRF token are derived from the cookie by HMAC" (U).
- **Failure case:** As written, the PKCE secret seems to be in the browser cookie. Then the cookie alone is the PKCE secret, and whoever reads the code and the cookie in the browser has both. The HMAC secret has no stated source; if it ends up in the database or in `.env`, the database holds what lets a reader act, which §5.4 wants to avoid.
- **Correction:** PKCE secret = HMAC(server secret, attempt cookie) or kept on the server, never in the cookie as such. The server secret: a file made at start with mode 0600, like the fake's client secret; never in the database, log, `.env` or command line; a new one ends all sessions, and that is acceptable.

### Finding 15 (Low): the database should set the step-up times itself

- **Where:** `step_ups.expires_at`, `auth_time`; I1 "not older than 5 minutes on database time".
- **Correction:** `created_at` DEFAULT `now()` and forced by the insert trigger; CHECK `expires_at = created_at + interval '5 minutes'` (or I1 uses `created_at` alone). Then a program cannot write a step-up that lives longer. The limit (1) of §4.2 still holds: whoever has taken over `revenueos-web` can make step-ups.

### Finding 16 (Low): rule 10 cannot see inside `domain_events.payload`, and the chain needs a fixed column list

- **Where:** rule 10, §9.4 "met today for `audit_log` and `domain_events`"; §9.3 "row hash = SHA-256 of the canonical JSON".
- **Failure case 1:** `domain_events.payload` is one `jsonb` column (migration 0003). A check per column calls it one class; a later event type that puts a name into it passes. Today `events.py` says payloads are "never free-text intent or PII", and the goal workflow is started with IDs only (`consumer.py`, `GoalRef`), so it holds today.
- **Failure case 2:** If a migration later adds a column to a record table, the canonical JSON of old rows changes, and `verify` fails for every old export, or the sealer recomputes.
- **Correction:** (1) The rule-10 check also reads the payload models of `events.py`: every field has a class, and `content` or `person` in a record table is red. (2) The row hash is over a fixed list of columns per source and contract version, written in the chain row or in the manifest; "canonical JSON" is defined (types of time, numbers, NULL, order of keys).

### Finding 17 (Low): erasure cannot reach the workflow history, so make "IDs only" a rule with a check

- **Where:** N9-54 ("in no … workflow history").
- **Correction:** Say it as a rule with a CI check, not only as a test of one marked name: inputs and results of workflows and activities carry IDs, codes and numbers only. Today the start passes IDs (see 16). A history that once held a text cannot be erased by S09.

### Finding 18 (Low): self-approval through a second account (Q-300)

- **Assessment:** The design is honest: the program cannot see that one human has two accounts. A supervisor who is also the admin of the customer's provider can make a second account, give it an approving role and approve their own goals (D-17).
- **Correction (suggestion, the owner decides Q-299 and Q-300):** giving an approving role is shown to all other supervisors and the business owner and stands in the export; the confirmation "this person has no other account here" is recorded with the grant.

### Finding 19 (Low): the sign-in start can be filled by a stranger

- **Where:** §5.1 "at most 5 a second" for `GET /session/start`.
- **Failure case:** If the limit is global, one stranger with a valid organisation code blocks sign-in for every tenant, and `sign_in_attempts` fills with up to 3,000 rows per 10 minutes.
- **Correction:** Limit per connection; expired attempts removed by a fixed technical value (like the 7 days of D-01), which is not personal data and so does not need Q-295. A real limiter stays due in S10.

### Note 20: additions to the isolation suites (§8)

List routes and cursors that hold an ID of tenant B; filter parameters; column grants; sequences; functions made by any role other than the owner (the init script revokes EXECUTE from PUBLIC only for the owner's functions); and **no program role may write `identity_connections`** (its addresses are the only input of the egress package, so this is the SSRF test of the database side).

### Note 21: names from the provider are hostile input

`display_name` and `email` come from the customer's provider. Besides page, file and log (N9-72), they must never reach a model's input. Add that to S09-SEC-12.

### Note 22: which login reads the session

§5.4 reads session, user, roles and tenant in one statement; §4.2 lets only `revenueos_identity` read a session. Say that this statement runs on the identity login with the named-row policy, and that the API's own connection then sets the tenant from the Principal, as it does today with the token. There is no lock there, so one statement is right (unlike finding 4).

### Note 23: what I checked and found right

The SameSite trap and the use of `127.0.0.1` against `localhost` (§5.1; untested in browsers, as the design says); session cookie set only in the callback; one page for unknown and closed codes; e-mail never joins an account; `users.id` is ours, not the provider's subject (so N9-03 holds); the egress rules (resolve once, check every answer, connect to the checked address, no redirect, no proxy settings) and that no test opens an outside connection; `user_roles` CHECK without `platform_sre` and `agent`; FOR SHARE on `users` through an `effect_lock` column, as `tenants.effect_lock` today; "Rejecting, withdrawing, pausing, cancelling and pressing a stop never need a step-up" (the safe side stays free); the export holds no content column and is JSON lines; a download is recorded before the first byte.

## 3. The points I was asked to look at

| Point | Answer |
|---|---|
| Sign-in flow against OIDC and OAuth | The shape is right as I know it (code flow, PKCE S256, `state`, `nonce`, server side, fixed addresses). Findings 2, 10, 12, 13, 14. **Not checked against the standards: the sites are not reachable here** |
| Own checker or library (Q-305) | Acceptable with the five conditions of finding 11. Owner's choice |
| Step-up bound by the database | Right in intent; not buildable as written (finding 1); binding and one-use need finding 2 and 3 |
| Removing a right for running goals (S04 §23 no. 5), lock order | Right in intent; finding 4 (second statement, ender's lock in the database) and finding 7 (one list, S05 lock in it, role end touches no goal) |
| Erasure against append-only records | §9.4 is honest and the hard rule 10 is the right lever; finding 16 and 17 make it checkable. Q-297 and Q-298 are for a lawyer |
| Retention without a default | Right, and the CHECKs make it hold; finding 6 for setting a rule |
| Egress package | Right; Note 20 for the database side |
| Tests from the live catalogue | Right, with planted faults; Note 20 |
| What S07 needs | D2 changes from `assurance` to `step_up_id` with I1; the login that writes `approval_decisions` needs the reads of finding 1; condition 9 in D1 needs the second-statement read of finding 4; the `users` place in the S07 lock list (finding 7); `test_step_up` refused from 0010 on, old rows stay marked. N7-14 stays |
| What can be left out | I agree with the table in §1. I would not leave out the rule-10 and catalogue checks from S09a (finding 9) |
| Split S09a and S09b | Supported, with finding 9: the outside test must cover S09b, or the exit is claimed only at S09b. Owner's choice (Q-315) |

## 4. What a v0.2 needs, in short

1. A table act → login → consuming table → reads (finding 1).
2. Step-up fields in `sign_in_attempts`; a step-up callback makes and ends no session; same connection and subject (finding 2).
3. UNIQUE `step_up_id` per consuming row (finding 3).
4. "Roles in a statement of their own after the lock"; the ender's lock in a trigger (finding 4).
5. I2 with a lock on the supervisors' rows (finding 5).
6. Retention rule as a step-up act, `keep_days > 0`, a shorter rule only after a wait (finding 6).
7. One lock list with the S05 lock; the role end touches no goal (finding 7).
8. Which form for the synthetic path (finding 8).
9. Outside test and S09b (finding 9).
10. Time rules as inequalities (finding 10).

Findings 11 to 19 and the notes can go into the security test list.
