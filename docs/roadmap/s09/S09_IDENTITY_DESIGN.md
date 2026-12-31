# Revenue OS: S09 design, enterprise identity and isolation (draft v0.5)

- **Date:** 2026-12-31. **Changed after the review** `REVIEW_S09.md`; appendix A answers each finding. v0.3 takes in the last reading `REVIEW3.md`; appendix C. **v0.4 takes in the look at v0.3** (`REVIEW3.md` §6), the operator command for a supervisor, and the seams with S10; appendix D. The older versions are kept beside this file. The reviewer said yes to v0.4 (`s10/REVIEW_S10.md` §5). v0.4.1 changed only the inbound login in §4.2; the reviewer said yes (§7 there). **v0.5 takes in SR-154 and SR-155: the end of a role waits for no effect and no other program, and the clean-up login only calls functions;** appendix E. **Its changed lines have not been reviewed.**
- **Status:** design only. No code, no stack, nothing in the main tree, nothing run.
- **Belongs to it:** `S09_DECISIONS.md` (Q-291 to Q-315 and Q-317, all **proposed**, none registered).
- **Marks:** (C) read in the code at `4007ba7`; (C3) read in the sign-in work of S06a, `061df13`, not merged; (B) blueprint; (R) roadmap branch, not ratified; (S5) to (S8) drafts of those stages, S07 in its v0.2.6, S08 in its v0.3; (T) tried by the reviewer on small tables; (U) my assumption, not tried; **(unchecked)** a statement about a standard that nobody here could open (appendix B).
- S05 to S08 are drafts and are under review. Every number and name taken from them can change.
- Nothing here is legal advice.

## 1. Goal, and what is not in S09

Blueprint row S09 (line 1228): "Production OIDC+SSO adapter, step-up, RLS test hardening, tenant storage, retention, audit export, privacy workflow". Prerequisite: "S08 + DPA/privacy design". Exit: **"Independent tenant isolation/SSRF/injection tests pass"**.

**The most important sentence of this design:** the exit asks for *independent* tests. No agent, and nobody who built the system, can deliver that. We can prepare it and test ourselves first; **the gate stays BLOCKED until a person from outside has tested and written a report** (§12).

**In S09,** built in two parts, S09a and S09b (§16): people sign in at an identity provider (here a local fake) and get exactly the roles that our database gives them. Taking a role away works at once, also for goals that are already running. Sensitive acts need a fresh, stronger sign-in, and the database checks it. Every table and every route is tested against a foreign tenant. Content can be erased, by period or on request, while the proof that something happened stays. The audit records are sealed in a chain and can be exported.

| Not in S09 | Why | When |
|---|---|---|
| A real identity provider, any network beyond loopback, cloud, staging | Task; `DEPLOYMENT_PROFILES.md` puts staging in S10 (Q-302) | S10, H6 |
| Admin plane, break-glass, dual control, creating and suspending tenants by a screen | Not in the blueprint row, and not needed for the exit. Operator commands stay (Q-17, Q-303) | Before H6 |
| SAML, SCIM, group mapping, sign-out sent by the provider (back-channel) | OIDC is enough for SSO; the rest "if contracted" (B §20.1) | With a customer |
| Object store, signed links | There is no file above a few MB (Q-310) | S10 |
| Signature of exports with a protected key, storage that nobody can overwrite | Needs a key service | S10 |
| Rate limiter, own process for the relay, own role for the activity worker | Due "first non-local deployment" (S02-SEC-58, -59, Q-178). S09 is not one | S10 |
| Correcting data by a tool; a viewer for audit records | Small need; erasing and entering again is enough | Later |
| Hosting region | Nothing is hosted (OPEN-03, Q-301) | Before S10 |
| Access for outside agents, delegated principals | R says "decide at S09": the answer here is no (Q-315) | G7 |
| Real retention periods, legal texts, the DPA, who answers a request | A person and a lawyer | Before G5 |

## 2. The design in short

```
browser --(1) start, organisation code--> revenueos-web --(2) redirect, PKCE, state, nonce--> identity provider (local fake)
browser <-------------------------------- (3) code ------------------------------------------'
revenueos-web --(4) one fixed address, code -> ID token--> identity provider
      | (5) signature, issuer, audience, nonce, time
      | (6) connection -> tenant;  subject -> user;  user -> roles FROM OUR DATABASE
      v
   server session (random cookie, only its hash is stored)
      |  every request: session, user, roles and tenant are read again
      v
   Principal -> API as today -> sensitive act? -> step-up bound to exactly this act -> trigger in the database

content fields --(period over, or request approved)--> erased by the clean-up role, only rows named in an order
record tables  --(sealer, own role)--> chain of hashes --> export file --> verify command
```

**Ten rules carry the design:**

1. **The provider says who somebody is. Our database says what they may do.** No right comes from a token alone, also not on the old test path (§5.4).
2. **A connection to a provider belongs to exactly one tenant.** So the provider of customer A can never sign anybody in to customer B.
3. **The browser never holds a token,** only a session cookie. The API accepts no token from outside.
4. **Taking a right away works with the next request and before the next effect.** Nothing is cached.
5. **A step-up is for one act.** It names the person, the session, the object and its hash, is good for 5 minutes and one use, and the database refuses the act without it. "One use" is a unique key, not a question in a program.
6. **There is one place that may open an outgoing connection,** and it knows only fixed addresses. No user, token, document or model gives it an address.
7. **Isolation is tested from the catalogue, not from a list somebody wrote.** A new table or route without a test turns the build red.
8. **Erase contents, keep the skeleton.** IDs, times, states, money and hashes stay; texts and names go.
9. **No period, no deletion; and no real data.** A missing period is reported, never guessed.
10. **A record table never holds a content field.** Only so can records be unchangeable and people erasable (§9.4).

## 3. What exists, and what is missing

| Exists | Where | For S09 |
|---|---|---|
| Verifier for a synthetic token: EdDSA only, no key from the token, one 401 | `apps/api/.../tokens.py` (C) | Stays for `revenueos-api` in `local` and `test`, **but its roles must also stand in `user_roles`** (§5.4). `revenueos-web` no longer uses it |
| `Principal(sub, tenant_id, roles, …)`; every route gets it from `_authenticate` | `app.py` (C) | The one seam. It gets a second implementation (§5.4) |
| Start check: no synthetic key outside `local` and `test` | `profile_safety.py` (C) | Unchanged |
| Tenant state read in every request, no cache | `app.py`, Q-69 (C) | Same for session, user and roles |
| `platform_sre` has no right on tenant data; `agent` never mixes with a person | `capabilities.py`, D-47 (C) | Unchanged, and repeated by a CHECK |
| Supervisor may not resume: no step-up exists | `STEP_UP_ROLES`, D-35 (C) | Opened by §6 |
| **The roles of the person who made a goal are frozen in `goals.requested_roles`** | migration 0005; `policy/decision.py`, `_rights_of` (C) | Accepted at the S04 gate until S09 (§23 no. 5). Closed by §7 |
| FORCE RLS on every tenant table, one policy text, a catalogue with grants and policies as data | `role_catalog.py`, `tenancy.py` (C) | Used. The *cross-tenant tests* are run mainly for the app role: §8 |
| `audit_log`: insert only, only `goal.command`; the app role cannot even read it | migration 0003 (C) | Stays. A second record table for all other acts (§9.1) |
| Clean-up role with one right: DELETE of expired `goal_requests`, given by an operator step | `purge.py`, D-37 (C) | Gets the erasing, the same way |
| No outgoing connection in any program, checked by a scan with an empty allowlist | `tests/ci/check_no_outbound.py` (C) | Gets its first and only entry (§5.3) |
| Session, cookie, CSRF, `Origin` rules, 30 minutes and 8 hours; test persons without a password; sessions in memory | `apps/web-server` (C3) | The rules stay. People, sign-in and memory are replaced |
| Table `step_up_confirmations`, `confirmation_id` in approvals and releases, trigger D2, approver login | (S7) | **The same table and columns are used.** The test step-up ends, the writer changes (§6) |

Missing: users, memberships, stored sessions, a provider connection, step-up, retention, erasure, chain, export, a request of a person. There is no route for any of them.

## 4. Data: migration 0010, contract 0.12.0 (U)

House rules as before. Planned after S08 (0009 / 0.11.0); who merges later rebases. **S09a: 0010 / 0.12.0. S09b: 0011 / 0.13.0.**

### 4.1 Tables

| Table | Key | Content and constraints beyond the usual |
|---|---|---|
| `identity_connections` (a) | `id` | `issuer`, `client_id`, the three addresses (authorise, token, keys) as text, `id_token_alg` (**one** of `RS256`, `ES256`), `sends_iss`, `step_up_acr` (list), `org_code_hash`, `state` (`active`, `closed`), `environment` **CHECK `= 'test'`**. UNIQUE `(issuer, client_id)`: one connection, one tenant. Never a secret. **No role of a program may write it;** only the operator command |
| `users` (a) | `id` = the `sub` of the Principal | `connection_id`, `subject`, `display_name`, `email`, `erased_at`. **No login of a program may update it** (R1); a name is erased by an owner function (§9.2). UNIQUE `(connection_id, subject)` where `subject` is set. Without a role a person can do nothing: that is "waiting", and no column is needed for it |
| `user_locks` (a) | `tenant_id, user_id` | One column, `effect_lock`, that can hold only one value (CHECK). It is there to be locked by effects (§7). **No foreign key in either direction.** Made in the same transaction as the user; no row there: every effect of this person is refused |
| `user_roles` (a) | `id` | `user_id`, `role` **CHECK in the three tenant roles; `platform_sre` and `agent` are impossible**, `given_by` (empty only for a supervisor entered by the operator, §5.6), `given_at`, `no_other_account` (the supervisor's confirmation, §5.2), `confirmation_id` |
| `user_role_ends`, `user_ends` (a) | `role_id`; `user_id` | By whom, when, `confirmation_id`. A row here ends the role, or the person with all roles. Nothing is changed or deleted, so "who had which right when" can always be answered |
| `role_end_locks` (a) | `tenant_id` | One row per tenant, made together with the tenant. One more column, `row_lock`, that can hold only one value. It holds no data; it is there to be locked (I2) |
| `operator_role_entries` (a) | `role_id` | Insert only, only the migration login: tenant, name typed at the computer, reason (10 to 200 signs), database time (§5.6). The catalogue of §9.2 has name and reason as `person` and `content`; so this is no record table and does not stand in the chain |
| `sign_in_attempts` (a) | `id` | Hash of `state`, `nonce`, hash of the sign-in cookie, connection, `purpose` (`sign_in`, `step_up`), return path from a closed list, `created_at`, `used_at`. **For a step-up also `session_id`, `act`, `object_id`, `object_hash`; CHECK: all four are set exactly if `purpose = 'step_up'`**. For a sign-in the callback adds `user_id`, `auth_time`, `verified_at`, and the last step `finished_at` (§5.2) |
| `sessions` (a) | `id` | `session_hash` UNIQUE (SHA-256 of the cookie), `user_id`, `auth_time` (may be missing), `last_act_at`, `expires_at`, `ended_at`, `end_reason` |
| `step_up_confirmations` (S7; changed by a) | `id` | S07's table with `purpose`, `subject_id`, `scope_hash`, person, `created_at`. `session_ref` becomes `session_id` with a foreign key. New: `attempt_id` UNIQUE, **no foreign key** (attempts are deleted after a day), `acr`, `auth_time`, `assurance = 'oidc_step_up'`; more purposes (§6.1). `created_at` is set by a trigger, whatever the program sends. There is no "valid until" that a program could write: the age is counted from `created_at` |
| `goal_resumes` (a) | `goal_id, row_version` | Who resumed, as which role, `confirmation_id` (§6.1). A step out of `paused` by "resume" needs this row |
| `governance_log` (a) | `id` | Insert only. `act` (closed list), actor, `object_type`, `object_id`, `outcome`, `reason_code`, `confirmation_id` (**not** unique: "given" and "used" may both name it), `request_id`, database time. **No free text, no name, no address** |
| `seal_locks` (b) | `tenant_id` | As `role_end_locks`, for the sealer (§9.3). A table of its own, because another login locks it |
| `record_chain` (b) | `tenant_id, no` | Insert only. `kind` **CHECK `= 'row'`** (S10 adds one more, §9.3), `source` (table), `source_id`, `form` (number of the column list, §9.3), `row_sha256`, `chain_sha256`. UNIQUE `(source, source_id)` |
| `audit_exports`, `export_files`, `export_downloads` (b) | `id`; `export_id`; `export_id, no` (1 to 3) | Period, purpose code, state, counts, last chain number and hash, SHA-256 of the file; bytes in a table of their own (≤ 20 MB, U), `expires_at`; one row per download. `confirmation_id` for the order and for each download |
| `retention_rules` (b) | `no` | Insert only: `data_class`, `keep_days` **CHECK > 0**, `decision_ref`, **`basis` CHECK `= 'test'`**, `effective_from` (set by a trigger, §9.2), `confirmation_id` |
| `privacy_requests`, `privacy_decisions` (b) | `id`; `request_id` | `kind` (`access`, `erasure`, `objection`, `correction`), `about` (`contact`, `user`, `other`) and its ID, `state`, `refusal_code`, `due_at` (NULL allowed: no period is known), who took it. The decision: person, hash of the list, `confirmation_id` |
| `erasure_orders`, `erasure_items` (b) | `id`; `order_id, item_no` | Order: `cause` (`retention`, `request`), `state`, the rule or the decision it rests on. Item: `table_name` from the catalogue, `row_id`, `result` (`erased`, `not_supported`, `kept`), `reason_code` |

(a), (b): part of S09. All keys start with `tenant_id`.

Changes to old tables: `tenants.data_kind` **CHECK `= 'synthetic'`**; the content columns of §9.2 may be NULL, each with a CHECK "NULL exactly if `content_erased_at` is set".

**What the database itself refuses,** by triggers and foreign keys in the pattern of S07's D0 to D5 (U). All of them demand `read committed`, as D0:

- **I1.** An act of §6.1 without its own confirmation: right purpose, object, hash and person, session of this person that has not ended, not older than 5 minutes on database time. **Used once** by a UNIQUE key in the table of the act, not by the trigger: with a trigger alone two transactions at once both got through (T, P2). The person must have a role that allows the act **now**.
- **I2.** A role that somebody gives themselves; the end of the last supervisor. **The trigger on `user_role_ends` and `user_ends` itself locks the tenant's row in `role_end_locks`, `FOR NO KEY UPDATE`, if the end concerns a role `supervisor` or a whole person;** no row there: refused. Then, in statements of its own, it checks that one **active supervisor** is left. That word has one definition, in one function: a role `supervisor` without an end, a user without an end, and a connection that is `active`. In every case it checks that the person who acts is a supervisor. So direct SQL is under the same lock, and nobody can forget it. (T: two last supervisors, 200 rounds, one left every time. Counting without a lock left a tenant with none, P4.)
   - **The end of any other role takes no lock at all** (new in v0.5, U). What kind of role it is stands in `user_roles`, which nobody can change; it cannot take away the last supervisor. If the person who acts loses their own role at the same moment, both are stored, as if this act had come first.
   - **Never the row in `tenant_locks`:** effects hold that one shared, and an end would wait for them (§7).
   - An end that comes back from the outside list after a restore (S10) and would take the last supervisor is refused too; it goes to a person (Q-317).
- **I3.** An erasure order with cause `retention` if no rule **in force** exists, the goal has not ended or the time is not over; with cause `request` without a decision of a person of the security role.
- **I4.** Any UPDATE or DELETE on a record table, for every role that a program uses (no grant, as today).

### 4.2 Rights (Q-293, open for the owner)

| Role | Used by | New rights | Not |
|---|---|---|---|
| **`revenueos_identity`** (new) | Only the sign-in part of `revenueos-web` | `identity_connections`: the row named by the organisation code or its ID. `sessions`: the row named by the cookie's hash; **or, only for reading `tenant_id`, `user_id`, `expires_at`, `ended_at` and for setting the end, the row whose ID stands in the attempt that was just used up** (H-03). INSERT sessions, attempts, `step_up_confirmations`, users (never a role); "used", "verified" and "finished" of an attempt, the row named by the sign-in cookie's hash; "end" and "last act" of a session; INSERT on `user_locks`; its own rows in `governance_log`. Reads users, roles, ends and the state of the tenant, after the tenant is known | Give a role. Read goals, contacts, approvals. Write `identity_connections`. **Update `users`; delete anything** (old attempts go through the clean-up, below) |
| **`revenueos_auditor`** (new, part b) | Only the command that seals and exports | SELECT on the record tables of §9.3; INSERT on `record_chain`, `export_files`; state of `audit_exports`; row lock on `seal_locks`. *S10 will ask for more columns for its list outside the database; that is a review of its own there* | Change a record. Read any content table. **Any advisory lock** |
| `revenueos_approver` (S7) | API, acts of a signed-in person | INSERT on roles, ends of roles and people, `retention_rules`, requests, decisions, orders with cause `request`, items, `audit_exports`, `export_downloads`; SELECT on `export_files` for a download and INSERT for the result of an `access` request; SELECT on `users`; lock on `user_locks` through `effect_lock`; row lock on `role_end_locks`. **For I1, SELECT on named columns only** (§6.1) | **Loses INSERT on `step_up_confirmations`.** Create or end a session; read `session_hash`; **update `users`** |
| `revenueos_app`, `revenueos_sender` (S7) | As today | SELECT `(tenant_id, id)` on `users`, the roles and ends; share lock on `user_locks` through `effect_lock`. `revenueos_app` also: INSERT on `goal_resumes`, with the reads for I1 (§6.1); INSERT of orders with cause `retention`, which I3 checks; **the second half of the end of a role** (§7): INSERT on `protection_settlements`, kinds `role_end` and `user_end` | Create a session or confirmation; read `session_hash`; **update `users`**. Sender: no session at all |
| `revenueos_inbound`, `revenueos_ingress` (S8) | As today | **Nothing from S09.** No right on `users`, roles or ends: no path of S08 needs them | Users, sessions, names |
| `revenueos_purge` | Clean-up command | **EXECUTE on the clean-up functions, nothing else** (SR-155, below). By an operator step (D-37) | **UPDATE or DELETE on any table.** Make or approve an order. **Any advisory lock** |
| `revenueos_agent`, `revenueos_monitor`, `revenueos_relay` | As today | Monitor: ages of requests, of unsealed records, of missing rules, all tenants, IDs and times only | Users, sessions, names |

**Who may take an advisory lock** (a proposal; part of Q-293). Two functions, and nobody gets one of the other 14, above all not the session forms:

| Login | `pg_advisory_xact_lock_shared(int, int)` | `pg_advisory_xact_lock(int, int)` | For |
|---|---|---|---|
| Owner of the database | – | Yes | Suspension; second half of a platform stop |
| `revenueos_app` | Yes | Yes | Effects; identity step of S05; second halves of a tenant stop and of the end of a role |
| `revenueos_approver` | Yes | – | Approval; release of a stop |
| `revenueos_sender` | Yes | – | Send |
| `revenueos_inbound` | Yes, for `tenant_locks` only (S08 §5.2; confirmed by the security reviewer) | – | A suspension also stops what it has in work |
| All others: identity, auditor, purge, ingress, import, agent, relay, monitor | – | – | Looking into `pg_locks` needs no right |

A login has the shared form **exactly when** the catalogue gives it UPDATE on `effect_lock` of `tenant_locks`, `platform_lock` or `user_locks`. Both come from one entry, and the catalogue test compares them. S09 changes nothing in this table: approver and sender get their form with S07, inbound with S08. Reasons and limits: lock list, rule 14.

**Looking up a row before the tenant is known** (organisation code, session cookie) uses the pattern that S08 proposes for its connector: the role sets one transaction-local value, and a restrictive policy shows only the row with exactly this value. Both values are random and long, so a program cannot list rows. No function with owner rights for this: a trigger runs with the rights of the login that writes, so that login needs the reads (T, P1).

**The clean-up functions** (SR-155; pattern of S05's 0006). They belong to the owner of the tables and run with that role's rights. A login that may delete from a whole table may also lock it against everybody (T); a function gives neither.
- `purge_goal(tenant, order, goal)`: the goal's row first, then what the order names below it, one goal per call and transaction. `purge_contacts(tenant, order)`: sorted by hash, no goal. `purge_user_name(tenant, order, user)`: one name. `purge_attempts()`: sign-in attempts older than a day. `purge_webhook_data` of S08 is replaced: from 0011 on it works only by order too.
- **Each checks for itself** what I3 checks, by the clock of the database: the order exists and is approved, the rule is in force **now**, the row is named in it and has not been done. The caller gives only IDs. An ID that is not in the order changes nothing.
- Tables and columns are fixed branches made from the erasure catalogue, no text put together into SQL; fixed `search_path`; the row policies must name the owner role too, otherwise the functions change nothing (S05 §8.6); EXECUTE only for `revenueos_purge`, taken away from everybody else. A test compares the branches with the catalogue.
- *Taken over,* this login can do early what is due and approved anyway, and hold the rows of one such order: a goal that has ended, or contacts. Nothing protective waits for them: a changed contact lets a foreign key pass.

**The second way to name a session** (H-03). At the callback of a step-up there is no session cookie, so the first way finds nothing (T: 0 rows). The policy therefore also shows the session for which this is true: an attempt exists that the sign-in cookie of this request names, its purpose is `step_up`, it was used up less than a minute ago, and it carries this `session_id`. The program does not hand over a session ID; the database takes it from the attempt. No wider right on `sessions`.

**Honest limits.** (1) Whoever takes over `revenueos-web` holds the logins app, approver and identity. They can make a session for any user and a step-up without the provider. The new role protects against the *other* programs, not against this one. (2) Whoever takes over the auditor can write a wrong chain, but not a wrong record. (3) The superuser can do everything, also recompute the chain (§9.3). This stays open as A-13 and RR-11 and is due before real data. (4) Whoever takes over the login app can hold any gate without end, because time limits do not bind a login that was taken over, and a grant counts for every class. Lock list, rule 14, says what limits the harm. (5) **The first half of the end of a supervisor or of a whole person waits for the row in `role_end_locks`.** Only the login approver can lock it, the same that writes these ends, and the operator. Taken over, it can keep them out for one tenant after the other. What is left then: ending single roles that are not `supervisor`, the tenant stop, and an operator who ends the session. (6) A taken-over identity login can refuse every step-up, and without one no role ends. Pressing a stop needs none.

### 4.3 Upgrade

New tables; old columns only become less strict. Roles from `infra/local/s09-operator.sh` before the migration, clean-up rights after it. The seed makes one connection per test tenant and `users` rows with roles, whose IDs are the `sub` values that the test persons already have, so the makers of existing goals are known. **A goal whose maker is not in `users` can no longer work: it is blocked with `requester_not_permitted`,** never let through. Downgrade refuses if anything was erased, or if a role, request or export exists.

## 5. Signing in

### 5.1 The flow (Q-304)

Authorisation code with PKCE (S256), in the server. `revenueos-web` stays what C3 made it: one process, loopback only, no setting for another host.

| Route | Rule | Does |
|---|---|---|
| `GET /session/start?org=…` | C3's rules for every request; at most 5 a second **per connection**, so a stranger with one organisation code cannot shut out the other tenants. An unknown code makes no row | Attempt row, cookie `revenueos_sign_in` (10 minutes), redirect to the provider |
| `GET /session/callback` | **The only route that may come from another site,** only as navigation, only GET with the answer in the query, only with that cookie. An answer as a form post is refused: a `Lax` cookie would not come with it (unchecked) | §5.2. For a sign-in then a redirect to the page `/signed-in`, for a step-up back to the card |
| `POST /session/finish` | C3's rule "change", but with the sign-in cookie instead of a session; `Origin` must be ours | §5.2 step 5: ends the old session, makes the new one |
| `POST /session/step-up` | C3's rule "change" | §6 |
| `GET /session`, `POST /session/renew`, `DELETE /session` | As in C3 | Unchanged for the app |
| `POST /session/end-all` | Rule "change" | Ends all sessions of this person |

**A trap that a local test does not show by itself:** the session cookie is `SameSite=Strict`, so a browser does not send it on a page load that another site started. Therefore the sign-in cookie is `Lax`, and the page after the callback needs no cookie. It is our own page, so **its request `POST /session/finish` carries both cookies,** the one of the sign-in and the one of an old session. Only there the new session cookie is set. The app then asks `GET /session` itself. Ports of `localhost` count as the same site. So the fake runs on `127.0.0.1` and the app on `localhost`; otherwise the test proves nothing (U).

The organisation code is random (16 characters), stands in the link that a customer gets, and is not the name of the company. An unknown code gets the same page as a closed connection, so nobody can find out who is a customer.

### 5.2 The callback, in this order

1. **Use up the attempt, before anything else,** in one statement with its own commit: set `used_at` where cookie and `state` fit, `used_at` is empty and `created_at` is less than 10 minutes ago. No row back: end. So of two callbacks at once only one sends the code. The attempt decides the connection, never the request. If the connection says `sends_iss`, the answer must have the right `iss`; a missing one is refused.
2. The code is exchanged at the fixed token address (§5.3), with the PKCE secret and the client secret.
3. **ID token:** see below.
4. **One transaction, for `purpose = 'sign_in'` only:** find the user by `(connection, subject)` or make one without a role; refuse a person with a row in `user_ends`; write user and `verified_at` into the attempt. **No session yet.** A step-up goes another way (§6.2): it makes no session at all.
5. **`POST /session/finish`, one transaction** (H-04). **First of all one conditional statement,** like step 1: `UPDATE` of the attempt named by the sign-in cookie, sets `finished_at`, only `WHERE finished_at IS NULL` and `verified_at` is less than 60 s ago, `RETURNING` the person. No row back: end, no session. So of two calls at the same time only one goes on. Then check `user_ends` again; if the person has ended, only `finished_at` is committed. **If an old session cookie came along, end that session,** whoever it belongs to; new session; `governance_log`. Commit, then the new session cookie, and the sign-in cookie is deleted.

**Why not end the old session in the callback:** the server cannot know it there. The old cookie does not come with the callback, for the reason of §6.2. **What stays:** until step 5 the old session is still good, at most about a minute after the callback. If step 5 never comes, nobody is signed in anew, and the old session goes on as if the sign-in had not happened. If the browser has lost the old cookie, nobody can name that session: it ends by its time or by "End all sessions".

**The ID token** (S = 60 s, all against database time):

| Part | Rule |
|---|---|
| Form | Three parts, strict JSON, canonical base64url; no `jku`, `jwk`, `x5u`, `crit` |
| Algorithm | **From the connection, not from the token.** The token's `alg` must be equal to it |
| Key | By `kid` from the fixed address. `RSA`, at least 2048 bits, exponent 65537, for RS256; `EC` with `P-256` for ES256. `alg` and `use`, if the key names them, must fit. Two keys with one `kid`: refused |
| Signature | RS256: PKCS#1 v1.5 with SHA-256, nothing else. ES256: exactly 64 bytes, r and s (unchecked); every other length and the DER form are refused before the conversion for `cryptography` |
| Who | `iss` exact; `aud` exactly our client ID, or a list with only this one (answers Q-62 for this path only); `azp`, if present, the same; `nonce` equal |
| Time | `now ≤ exp + S`; `iat ≤ now + S`; `exp − iat ≤ 3600`; `auth_time ≤ now + S`, if present |
| `auth_time` at a sign-in | May be hours old: that is what single sign-on means. It is stored; it may be missing |
| `auth_time` at a step-up | Must be there, and `≥ created_at of the attempt − S` |

**Secrets of the flow.** One secret of the server, in a file with mode 0600, made by the operator command; never in database, log, `.env` or command line. From it and a cookie, by HMAC with a label each: the PKCE secret (from the cookie of the attempt), `session_ref` and the CSRF token (from the session cookie). So the cookie alone is not the PKCE secret. A new file ends all sessions; that is acceptable. **Both are one operator command,** `s09-operator.sh new-session-secret`: it refuses while `revenueos-web` is connected, ends every session of every tenant and uses up every open attempt in the database (one commit), and only then puts the new file in place of the old one. Killed in between: everybody is signed out, the old file is still there; run it again. S10 uses it after each restore.

E-mail and name are only for display. **An e-mail address never finds or joins an account.** Somebody new has no role: they see "Your supervisor has been asked", and a supervisor gives a role with step-up (Q-299, Q-306). One human with two accounts cannot be noticed by the program (Q-300). So the supervisor confirms with each role "this person has no other account here" (stored), and every new role is shown to all other supervisors and owners of the tenant and stands in the export. At most 100 people may wait per tenant. The first supervisor of a tenant is entered by an operator command (§5.6).

A failure gives one page, "Signing in did not work", with a request ID. The reason stands only in the log, with codes, never with a claim, code or token.

**Own checker or a library (Q-305).** The repository has a reviewed, narrow checker for signed tokens. I propose to extend it by the two algorithms, with `cryptography`, which is already locked, instead of adding a package that accepts much more than we want. The danger of that is real: writing it ourselves is how such mistakes are made. So: published test vectors, the hostile fake of §10, and the outside tester gets this file by name. Candidates for the vectors are the Wycheproof sets for ECDSA P-256 and RSA PKCS#1 v1.5 (unchecked whether we can get them); their hash is pinned. If the owner prefers a library, the table above becomes its setting, and our strict check of the header stays in front of it.

### 5.3 The one outgoing connection (Q-309)

`packages/egress`, one function: `call(connection, purpose, form) → bytes`. It is the only file in the allowlist of `check_no_outbound.py`, and only the sign-in part may import it.

| Rule | How |
|---|---|
| Where to | Only the token and key addresses of the connection row, written by an operator command; no login of a program may change it (N9-33). **No discovery document, no route that sets an address, no address from a token.** So there is no input for SSRF |
| Which scheme | `https`, port 443. One exception: profile `local` or `test` and exactly `http://127.0.0.1:<port>` for a connection with `environment = 'test'` |
| Which address | Resolve once, check **every** answer, connect to the checked address, check the certificate against the name. Refused: loopback, private, link-local (with metadata), unique-local, multicast, reserved, IPv4 inside IPv6, number forms such as `0x7f.1` |
| Redirects, proxies | None. Settings such as `HTTPS_PROXY` are ignored |
| Limits | 5 s, 256 KB, JSON only |
| Keys | Cached 10 minutes. An unknown `kid` triggers at most one fetch a minute, so nobody can make us flood the provider |

The rules for public addresses cannot be used in S09, because no real provider exists. They are tested with a replaced resolver and connector; **no test opens a connection to an outside address.** SEC-041 for company pages (redirects, rebinding, real fetching) stays deferred until the first real source, as S05 says. It must then use this package.

### 5.4 From session to Principal

`_authenticate` gets an interface with two implementations.

**The session.** It runs on the login `revenueos_identity`, in one short transaction: read the session by its hash; that row gives the tenant; then read user, roles, ends and tenant. The Principal goes to the API, whose own connection sets the tenant from it, as today from the token. No lock: what is read later is only newer. It replaces C3's internal 60-second token. Nothing is cached.

**The synthetic token** (only `revenueos-api`, only `local` and `test`; decided by the orchestrator). The signature is checked as today. Then the roles are compared with `user_roles`: **a token that names a tenant role which this person does not have now is refused with the usual 401.** The Principal has the roles of the token, so a test can still ask with fewer.
- "Tenant role" means the three roles that `user_roles` knows. `platform_sre`, `agent` and unknown names cannot stand in that table; they have no right today and get 403 as before (`test_s02_authz.py`, `test_tenant_status.py`, C). If they counted too, those tests would turn from 403 to 401 without any gain.
- The fixtures of the old suites therefore need `users` and `user_roles` rows for the people they invent. **Only fixtures may change, no expected value.** The reviewer looks at this difference by itself.

- **A session ends** after 30 minutes without an act and 8 hours after sign-in (C3), on sign-out, when the user ends, when the connection is closed.
- `session_ref` and the CSRF token are derived from the cookie by HMAC, so the database holds nothing that would let a reader act (U; source of the secret: §5.2).
- 1,000 sessions as in C3, now per tenant, so that one customer cannot push out another.

### 5.5 Taking away (SEC-034, Q-307)

| What | Works from |
|---|---|
| Role ended, user ended, session ended, tenant suspended by us | The commit: next request, next effect |
| Person switched off **at the provider** | We do not hear of it. At most until the session ends (8 hours). Every act with step-up asks the provider and fails at once |
| Token of the provider stolen | Worthless here: we accept none, and a code needs our cookie and secret |
| Session cookie stolen | Until the session ends or the person uses "End all sessions". Acts with step-up are not possible with it |

### 5.6 The operator command that enters a supervisor (Q-317)

Decided by the orchestrator, open to the owner's objection; not the owner's words: **the command may enter a supervisor when the tenant has no active supervisor at all, and never otherwise.** That is so in a new tenant, after the connection to the provider was closed, and after a restore that lost a role (S10).

`s09-operator.sh enter-supervisor TENANT USER --by NAME --reason TEXT`, with the migration login, on the computer itself, in one transaction:

1. Locks the tenant's row in `role_end_locks`: the same one under which supervisors are counted (I2). The command that closes a connection takes it too.
2. In a statement of its own: the tenant is `active`; the user belongs to it, has signed in at least once, has no row in `user_ends`, and their connection is `active`; **the tenant has no active supervisor** (the definition in I2). Otherwise it refuses, names the reason and changes nothing.
3. Writes the role with `given_by` empty, the row in `operator_role_entries`, and a row in `governance_log` with IDs and the hash of the reason. One commit.
4. Reads the rows back and only then says "entered". If the answer to the commit is lost: "unclear, please look".

- **The database refuses it too.** A trigger on `user_roles` accepts an empty `given_by` only with the role `supervisor` and only from the migration login. It takes the row lock itself and then looks whether an active supervisor exists. The restrictive policy that keeps the approver login from this exception stays (§6.1).
- **It releases nothing and confirms nothing.** The new person signs in, has a second factor of their own at the provider, and confirms each act as usual, also the release of a stop.
- **Everybody in the tenant sees it:** a line on every page for 30 days, and for good on the page "People": who was entered, when, by whom at the computer, and the reason. The name is what somebody typed; the program cannot check it.

> **A tenant whose only supervisor has left the firm without handing over stays stopped.** No command of ours changes that.

For I2 forbids ending the last supervisor, so the row of the person who left still counts, and the command refuses. A second form that *replaces* supervisors would close this gap, but it can take a customer's rights away from its own people. **It is only a proposal under Q-317, not decided and not built.** I recommend it before the first real customer, and only with all five conditions:

1. Asking and doing are two steps. The request must name **every** active supervisor; otherwise somebody is left who can act.
2. A second named person confirms it with a sign-in and step-up of their own. Until operators have such a sign-in, the form cannot be used at all.
3. Seven days of waiting from then on, in database time.
4. Every named supervisor is told: on every page when they sign in, and by the operator on another way than our program. Everybody else in the tenant sees the request too.
5. Whoever is not gone stops it: by an objection without step-up, or just by signing in. An account of somebody who has left and still works must first be closed at the provider.

After the waiting time everything is checked once more and done in one transaction under the same row lock: the named roles end, the new one is entered. The negative cases get numbers if the owner agrees.

## 6. Step-up (Q-294)

### 6.1 Acts, logins, tables

Each act has a table of its own. In it: `confirmation_id` NOT NULL where the act needs one, **UNIQUE**, and a fixed `purpose` with a foreign key over tenant, confirmation and purpose. So a confirmation fits exactly one table and one row in it.

| Act = `purpose` | Who (CAPABILITY_POLICY §4) | Hash of the object | Table | Login that writes |
|---|---|---|---|---|
| `approve` (R2, S7) | Owner, supervisor; not the person who made the goal or chose the action | Scope hash | `approval_decisions` | approver |
| `release_stop`, tenant or connector (S7) | Supervisor, security | **The sorted list of the stop numbers that the person has seen** (H-08) | `stop_releases` | approver |
| `resume_goal`: goal with outreach; every resume by somebody who is a supervisor (D-35) | Owner, supervisor | Goal ID and version | `goal_resumes` | **app** |
| `give_role` | Supervisor | User, role | `user_roles` | approver |
| `end_role`, `end_user` | Supervisor | Role; user | `user_role_ends`, `user_ends` | approver |
| `set_retention_rule` (b) | **Security** (safe default; the owner decides, Q-299) | Class and days | `retention_rules` | approver |
| `order_export`, `download_export` (b) | Supervisor, security | Period and purpose; the file's hash | `audit_exports`, `export_downloads` | approver |
| `decide_request` (b) | Security | The list with all its items | `privacy_decisions` | approver |

**What the two logins may read for I1** (Q-293), under the tenant policy, and nothing more:
- `step_up_confirmations`: `tenant_id, id, session_id, user_id, purpose, subject_id, scope_hash, assurance, acr, auth_time, created_at`;
- `sessions`: `tenant_id, id, user_id, expires_at, ended_at`. **Never `session_hash`.**

**Where it may be missing:** in `approval_decisions` for a rejection; in `stop_events` for pressing; in `goal_resumes` if the goal has no outreach and the person has no supervisor role (as `resume_refusal` today, C); in `user_roles` for a supervisor entered by the operator command (§5.6). A restrictive policy keeps the approver login from using that last exception.

**One confirmation for a list of stops** (H-08). A provider that changes its format can cause a hundred stops; with a trip to the provider for each one somebody would soon loosen the rule. So the person confirms once, over the list on the screen. There is still one release row per stop, a stop can be released only once, and **one that is not on the list goes on.** S07 builds it: the table `stop_releases` has the list (1 to 200) and uses the confirmation once; each release row in `stop_events` points to it and is written in the same transaction, which the database checks (S07). While the tenant is suspended nothing can be released (S07, lock list place 2). The server makes the list from the open stops that the person was shown. In the attempt `object_id` is then the ID chosen for this row in `stop_releases`, `object_hash` the hash of the list.

The release of a **platform** stop is not here: it is an operator command, and its table has no tenant while a confirmation has one, so S07 asks for a name and a reason there, no confirmation (S07 §8). S09 does not change that.

All other cells with `A*` have no route and stay closed. Rejecting, withdrawing, pausing, cancelling and pressing a stop never need a step-up.

### 6.2 The way

1. The person presses *Approve*. The app sends `POST /session/step-up {act, object_id}` with the session cookie. **The server reads the object's hash itself,** with the login that already may see the object, and stores session, act, object and hash **in the attempt.** It sets the sign-in cookie of this attempt.
2. Redirect to the provider with `max_age=0`, the required `acr` and a new `nonce`.
3. Callback as §5.2, steps 1 to 3. Then, **only with values from the attempt,** never from the request:
   - the session of the attempt has not ended;
   - connection **and** subject are those of the session's person (a subject is unique only within its connection);
   - `auth_time` as in §5.2, `acr` in the connection's list. If one is missing: refused; we never assume it.
   - Then one row in `step_up_confirmations`. **No session is made and none is ended.** One exception: a different person came back. That is refused, and the session of the attempt ends.
4. Back to the same card. The person presses *Approve* again, now with the session cookie; the server checks that the confirmation belongs to this session, and the decision goes in. **The step-up never carries out the act.**

**Why the callback does not ask for the session cookie.** That cookie is `SameSite=Strict`, and the callback comes from another site, so a browser does not send it (§5.1). The binding is: the attempt was made in a request *with* the session cookie; the callback proves by the `Lax` cookie that it is the same browser; the act proves by the session cookie that it is the same session. Loosening the session cookie would be the worse choice.

**Which factors are good enough, and how fresh, is a decision of a person** (`CAPABILITY_POLICY.md` §9). The design only compares with a list in the connection. From migration 0010 on `test_step_up` is refused for new rows; old rows stay and stay marked. **With the fake, a step-up still does not prove who sits at the computer.** It proves that our side asks, binds and checks correctly. And that a request comes from the session it names is checked by the API; the database sees only that this session belongs to the person and has not ended.

## 7. Rights at the moment of the effect (Q-308)

Closes "a person's rights are fixed when they create a goal". A tool call, a new model run, a send and a booking need rights that are in both: `goals.requested_roles` **and** the present roles of the maker. So a right that is taken away works at once, and one that is given later does not widen an old goal.

- `lock_goal_for_effect` (C) also takes the maker's row in `user_locks` with a share lock, **and directly before it the user gate, shared** (class 5004, in the form that S04 builds for tenants; H-06). `share_row` of S04 takes both, one call for each user; S09 adds the kind of row (lock list, rule 5). **The roles and ends are read in a statement of their own, after all locks,** as `_AFTER_LOCKS_SQL` does today for goal and tenant. This sentence decides whether the rule holds: with lock and read in one statement PostgreSQL returned a role whose end was already committed (T, P3b). A test merges the two on purpose and must turn red.
- **At a send three people count:** the maker of the goal, the person who chose the step (`chosen_by`, S7, S8) and the one who approved. All three are locked one after the other, sorted by ID. S07's trigger D1 gets this as condition 10, and it refuses if the user gates of these three are not held, as it already does for tenant and platform. How it looks into `pg_locks` stands once, in S07 (T: with a careless comparison it fails for about half of all IDs).
- **Ending a role has two halves,** like a stop in S07 (§8 there). *First* the login approver commits the row in `user_role_ends`, without waiting for any effect and for no other login (I2). From then on every effect that begins sees it. *Then* **the login app** writes, in a transaction of its own, the row in `protection_settlements` (`settle_act`, S07 D6), kind `role_end` or `user_end`. Its trigger takes the **user gate alone** (`hold_gate`) and after it the row in `user_locks` `FOR NO KEY UPDATE`, only to know that the earlier transactions are over, and sets the time. The API does it at once; **if it does not get through, an activity repeats it until it is there** (R2), and the monitor starts that activity. It must be app, because the approver has no right to the exclusive form (§4.2). The API has both logins. (T for the second half of a stop, 300 rounds; for a role not tried.) Without the gate it could wait without end while the person goes on in another role (T); with it at most 0.04 s with 16 effects at once (T).
- **What the screen may say** (H-05). The lock shows only that no *transaction* of this person is open. A call to the mail provider or to a model starts after the commit and can last longer. So the answer has two parts, as at a stop in S07: `settled` (gate and lock reached), and `started_and_open`: the sends without a result for which this person is maker, chooser or approver, and the running model calls of their goals.

| State | Words |
|---|---|
| Stored | "Removed. Nothing new will start." |
| Not settled after 10 seconds | "Removed. We are still checking what had already started." |
| Not settled after 30 seconds | The same, and "This check is being held up. Support has been told." The monitor names the holder (S07 D6) |
| Settled, something open | "Removed. **N had already started. We cannot call them back** and are checking what becomes of them." |
| **Settled and nothing open** | "Removed. Nothing of this person is running any more." |

  The count is read in a statement after the lock, and again whenever the screen asks. A send whose result stays unknown stays in the count until S07 has settled it.
- *Why not one lock before the end,* as v0.1 had it and the first review proposes: the end must count at once and survive a killed command. The gate makes the waiting fair; it does not make it unnecessary to commit first.
- **The end of a role touches no goal** (decided by the orchestrator). Goals are blocked by the next effect that finds no right.
- **Who blocks what:** a send that finds no right blocks only its **action**, reason `requester_not_permitted`. The sender has no right to change goals. The goal becomes `blocked`, with the same reason, by the next path that locks it exclusively from the start (`lock_goal_for_effect`). If nothing but sends is left, the workflow of the goal does it, in a transaction of its own, when it learns that the action is blocked (U).
- **One lock list for S04 to S09** stands in `LOCK_ORDER_S04_S09.md` (v0.5), with the lock of S05 in it. The user gate and the row in `user_locks` are at place 4: after goal, tenant and platform. **Contacts have place 4a:** the clean-up empties them sorted by hash, in transactions without a goal; "one goal at a time" does not help there, because a contact belongs to the tenant (T: 7 deadlocks without an order).
- **Checked against R1** ("no login of a program may update, delete, truncate or maintain a parent of a protective table"), all foreign keys of the three tables:

| Row | Points to | Who may change the parent | Result |
|---|---|---|---|
| `user_role_ends` | `user_roles` | Nobody (insert only) | Fits |
| `user_role_ends`, `user_ends`, `user_roles`: the person, who acted | `users` | v0.4.1: app, approver, sender (`effect_lock`), clean-up (name). **v0.5: nobody** | **Did not fit, fits now** |
| `user_role_ends`, `user_ends`: `confirmation_id` | `step_up_confirmations` | Nobody (insert only) | Fits |
| All | `tenants` | v0.4.1: app, approver, sender, inbound. **From S05's 0006: nobody** | **Did not fit, fits now** |
| *One step further:* `step_up_confirmations` | `sessions` | Identity ("end", "last act") | Stays: the same login writes the confirmations, so the lock gives it nothing that it could not refuse anyway. No other login may update `sessions` |

  A unique key can hide a wait too: two inserts of the same end wait for each other. Only the approver login writes these tables, so no *other* program can do it.
- A model call that is already running is settled as after a stop. Nobody can take the goal over in S09; a colleague cancels it and makes a new one.
- Goal and session of a person whose role ended stay readable for the others.

## 8. Isolation tests that cannot forget anything

The controls exist. S09 changes how they are tested:

| Suite | From which source | Turns red if |
|---|---|---|
| **Tables:** every program role × every table × SELECT, INSERT, UPDATE, DELETE, with tenant A set and a row of tenant B, and with nothing set | `role_catalog.GRANTS` and the live catalogue | A cell shows, writes or changes a foreign row; a table has no row factory; a role can do something that the catalogue does not list |
| **Named rows:** the lookups by code, cookie and connector (S8) | List of restrictive policies | A second row can be seen, by empty, wrong or partial value |
| **Routes:** every route of the running app × an ID of tenant B, and an unknown ID | `app.routes` | The two answers differ in anything but the request ID; a route is not in the list |
| **Jobs:** a workflow, activity, relay event, clean-up and export with IDs that do not belong together | Registered activities and event types | Anything of tenant B is read or written |
| **Lists:** every list route, cursor and filter with an ID of tenant B in it | `app.routes` and the parameter models | A foreign row or a different answer appears |
| **Around the tables:** column rights, sequences, functions of every owner; no program role can write `identity_connections` | Live catalogue | Anything more than the catalogue file names |
| **Files:** export of A with the session of B, of another person of A, after expiry, with a path instead of an ID | – | Anything but 404 |
| **Pools:** interleaved requests of two tenants on one connection | Exists for goals (C) | Extended to the new routes |

Each suite has a proof that it can fail: one planted fault per control (policy removed, filter removed, lock removed). A test that never turned red counts for nothing. The suites run on both ways in, session and synthetic token.

**Known and left open:** every role can see the approximate number of rows per table in PostgreSQL's own catalogue (SR-82, "before a pilot with more than one real customer"), and response times are not compared (RR-06).

## 9. Records, retention, erasing, export

### 9.1 What is recorded

`governance_log` gets: sign-in, sign-out, session ended; step-up given or refused; role given or ended; user ended; connection changed; stop released; retention rule set or shortened; request received, decided, done; order carried out; chain checked; export ordered, made, downloaded, expired. In the same transaction as the act. Refused acts of a signed-in person: one row. **Failed sign-ins of an unknown person go to the log file only,** otherwise a stranger could fill the table.

### 9.2 Erase contents, keep the skeleton (Q-311)

A goal cannot simply be deleted: about twenty tables point to it, directly or through others (with the drafts of S05 to S08), `audit_log` points to its events, and D-23 forbids deleting audit records before a lawyer has set the time. So S09 deletes **contents**.

**The erasure catalogue** is a file with every column of every table and one of four classes:

| Class | Examples | On erasure |
|---|---|---|
| `skeleton` | IDs, times, states, versions, codes, money | Stays |
| `content` | `goals.original_intent`, `goal_spec`; `tool_calls.arguments`, `result`; `model_calls.answer`; quotes, documents, company names (S5); chat messages (S6); `action_intents.content` (S7); reply text and raw webhooks (S8) | Becomes NULL; whole rows only for bodies and files |
| `person` | Name, address, job of a contact; name and e-mail of a user; attendees | Becomes NULL |
| `proof` | Hashes, record tables, suppression | Stays, with a reason per column |

A test compares the file with the live database in both directions. **A new column without a class stops the build.** The same file has a class for **every field of every event payload** in `events.py`: `domain_events.payload` is one column, and a check per column cannot see into it. File and tests belong to S09a, so that no new debt grows while S09b is built. The privacy maps of S04 to S08 are the source; where they say "with goal", the class says what really happens.

After an erasure a screen says "Deleted on 3 March", never an empty field. `NULL` with a CHECK is chosen so that no program can take a deleted text for an empty one.

**Two causes, one way:** an order with a list of rows, checked by the database (I3), carried out by the clean-up role **through the functions of §4.2** in small steps: one goal at a time, contacts by themselves in the order of their hash (§7), a user's name alone.

- **By period.** A daily step of the activity worker makes orders for goals that ended longer ago than the rule says. Data classes: `goal_content`, `contact`, `account`, `reply_text`, `raw_webhook`, `member`, `session`. Without a rule for a class: nothing is deleted and the monitor reports `no_retention_rule`.
- **Setting a rule is an act with step-up** (§6.1), at least 1 day. **A rule that is shorter than the one in force, and the first rule of a class, takes effect only after 7 days** (proposal; the trigger sets `effective_from`). Until then every screen of the security role and the monitor show it. A longer rule counts at once. **A newer row of the same class cancels one that still waits;** so entering the old rule again stops the shorter one for good. In force is the newest row that has taken effect and was not cancelled before. The clean-up checks the rule once more before each goal.
- **There is no default in the code, the seed or the documents (Q-295).** A rule can only have the basis `test`; a legal basis needs a new migration, as does `data_kind = 'real'`. The 7 days for the repeat keys of requests (D-01, D-23) stay. **A rule for audit records is refused** (D-23).
- **By request:** §9.5.
- **The name of a user is erased alone, and waits for no effect:** effects lock `user_locks`, no longer `users`. It is only allowed for a person with a row in `user_ends`; I3 and the function check it. The row in `user_locks` stays; it holds only IDs.
- **After a restore (S10)** an order can stand only in the list outside the database. S10 adds the cause `restored` for it, which only the migration login may write, with number and hash from that list; I3 then asks for these instead of a decision. In S09 this cause does not exist. The new tables of S10 need a class here like every other table, or the build stops.

### 9.3 The chain (Q-312)

`revenueos-audit seal` (role auditor, every 5 minutes) takes every row of the record tables that is not in the chain yet, in a fixed order, and appends: row hash = SHA-256 of the canonical JSON of a **fixed list of columns.** The list has a number (`form`), one per table and contract version, and stands in the contract with the form of times, numbers, NULL and the order of keys. So a column that comes later changes no old hash; chain hash = SHA-256 of the previous one, the number and the row hash. One tenant at a time: the sealer first locks the tenant's row in `seal_locks`, `FOR NO KEY UPDATE`; the auditor role takes no advisory lock (row not tried). Record tables: `audit_log`, `governance_log`, `domain_events`, and from S07 decisions, withdrawals, dispatches, receipts, suppressions, stops.

*Not chosen:* a chain written together with each record. Every command and every refusal of a tenant would then wait for the one before it.

**What it proves and what not.** A changed, removed or inserted record is found **from the moment it was sealed**. Up to 5 minutes before that it is not protected. And whoever controls the whole database can recompute the whole chain. Against that there is only a copy of the last hash somewhere else: `seal` also appends it to a file outside the database, and every export carries it. **In S09 this file lies on the same computer. It is a mechanism, not a protection.** Storage that nobody can overwrite comes with S10.

**After a restore (S10)** the chain goes on behind the last number of the copy *outside*, not behind the last one in the database, with one entry "restored, numbers … to … are lost". So no number stands for two records, and an old export stays right. For this the chain has the column `kind`. S09 knows only `row`, and `verify` refuses every other kind; S10 adds the second one to the CHECK, to the form and to `verify`.

### 9.4 The conflict: deleting against unchangeable records (Q-297, a lawyer)

Said openly, because no design makes it disappear:

| Record | Personal content that stays | Why it cannot simply go | What S09 does |
|---|---|---|---|
| `audit_log`, `domain_events`, `governance_log` | The ID of the user who acted | A changed row breaks the chain and the proof. D-23: never deleted for now | The ID is random. Name, e-mail and subject stand only in `users` and are erased there. **The remaining rows still show what one unnamed person did. Whether that is still personal data is a legal question** |
| Approval of a message | ID of the approver; scope hash | Proof that a person allowed exactly this | As above. The text goes, its hash stays. **Then we can prove *that* somebody approved, but no longer *what*,** unless somebody brings the text |
| Action, dispatch, receipt | Hash of an address or text | Proof that nothing was sent twice | Stays. **A hash of an address can be found by trying addresses.** It is not anonymous |
| Suppression | Hash of the address | If it goes, the person may be written to again | Stays, also after an erasure (Q-298; same question as Q-246 of S07 and Q-268 of S08) |
| Old exports in the hands of a customer | Names at the time of the export | Out of our reach | Noted in the request's result |
| Backups | Everything | S10 | No backup exists today. After a restore, all orders since then must run again; the list must lie outside the database (RR-15) |

The one hard rule that keeps the conflict small: **no record table may hold a `content` or `person` column, or such a field in a payload.** A test checks it against the catalogue. It is met today for `audit_log` and `domain_events`; `actor_id` is the ID (C).

**A second place that nobody can erase is the history of the workflows.** So this is a rule too: inputs and results of workflows and activities carry only IDs, codes, numbers and times. Today it is so for the start (`GoalRef`, C). A test in CI goes through the types of all registered workflows and activities and refuses every free text. S09 cannot erase a text that once stood in a history.

### 9.5 A request of a person (WF-12)

`received → checking → decided → running → done`; from `checking` also `refused`, from `running` also `needs_person`.

1. **Take in.** Owner, supervisor or security enters it. For `erasure` and `objection` about a contact, the address is suppressed in the same transaction. Stopping is always the safe side; the person asking is not kept waiting for our check.
2. **Check** who is asking, and whether the request is justified: a person, outside the program. The program only stores a code. **Who may do that, how identity is checked and how much time there is, are open** (Q-296). `due_at` stays empty until somebody decides it.
3. **Find.** By address: contact, goals, actions, replies, meetings. By user: `users`. **Names inside free texts cannot be found reliably.** The program searches the content columns of this tenant for the exact name and address and lists the places; a person looks and chooses. Another spelling is missed, and the screen says so.
4. **Decide.** Security role, step-up, over the list with its hash. What stays stands there with the reason.
5. **Stop and wait.** `block_actions` (S7). **An answer that nobody has worked on, because the tenant is suspended, is covered too** (S08 §9): body and text go, the item becomes `set_aside` with `erased`. Nothing is erased while a send of this contact is `dispatching` or `unknown` or a model call of the goal is open. After 24 hours: `needs_person`.
6. **Erase,** goal by goal, under the goal lock; then the contact in a transaction of its own. Then the adapters: `delete_for(address)` with the answer `deleted`, `not_supported` or `unknown`; the fakes know all three. `not_supported` is shown, never hidden.
7. **Proof:** per item what happened, IDs and codes only.

`access`: the same search. The API writes the result as a file into the same table with the same download rules; it contains content, so the auditor role never sees it. A person gives it out. `correction`: only recorded; the old contact ends and a new one is entered. **A contact that was erased and is imported again** is refused by its suppressed hash.

### 9.6 Audit export (WF-15, Q-313)

`POST /v1/audit/exports {from, to, purpose}`: supervisor or security, step-up, purpose from a closed list, at most 92 days, one at a time per tenant, 5 a day. The auditor command seals, collects, writes one file: first line the manifest (tenant, period, purpose, person, counts per table, first and last chain number, last hash, contract version), then one JSON line per record with its number, then the names of the users that still exist. **No content column, so no goal text, message or address.** JSON lines and not a table, so no spreadsheet runs a formula from a name.

`GET /v1/audit/exports/{id}/file`: only the person who ordered it, within 24 hours, at most 3 times, **each time with a step-up of its own** (one confirmation, one row). Each download is recorded **before** the first byte. Afterwards the bytes are deleted; row and hash stay. There is no link that works without a session.

`revenueos-audit verify FILE` checks file hash and chain without a database and says which part is proven: the rows between the first and the last number, and that they lead to the last hash.

**Tenant storage** in S09 is this one table behind a small interface (`put`, `get`, `delete`, always with tenant), with row security like all others. SEC-046 is tested as far as it applies; "signed link" stays open until there is one (Q-310).

## 10. The local identity provider

`tests/tools/idp`: a small server on `127.0.0.1`, started by a test or by `make demo-s09`. It is in no built package, and refuses to run unless `REVENUEOS_ENV` is `local` or `test`.

- Keys and the client secret are made at the start. The secret goes to `revenueos-web` as a file with mode 0600 in the folder of the run. Nothing in the repository, database, `.env`, log or command line.
- Its page shows the test persons of C3, with a button "with second factor". **So there is only one way to sign in to `revenueos-web`,** and it is the real code path; C3's list of persons moves here (Q-314).
- **Hostile modes, by a file of the test only:** wrong issuer, audience, nonce, key, `alg: none`, HS256 with the public key, `jku`, two audiences; `alg` other than the connection's; key of the wrong kind, two keys with one `kid`, ES256 signature in DER; times just inside and outside; `iss` left out of the answer; answer as form post; code used twice, code of another browser; answer of provider A in an attempt of provider B; `acr` missing or too low; old `auth_time`; another person at the step-up; slow, large, redirecting or silent; keys changed in between.

## 11. Orders of events and crash points

**Races, both ways round, with a barrier at the lock:** role ended ↔ tool call, send, approval, new session; session ended ↔ request; one step-up ↔ two uses; two callbacks with one `state`; two supervisors end each other's role, and with a third one left; the end of a role while 16 and 32 effects of this person run; erasure ↔ reply that is just coming in, model answer, new goal for the same contact; seal ↔ insert of a record with an earlier time; download ↔ expiry; retention plan ↔ late event of the goal.

| ID | Killed | Afterwards |
|---|---|---|
| K1 | Callback after the attempt was used up, before its commit | No session. Sign in again |
| K2 | Between callback and `finish`; `finish` after its commit, before the answer | No session, the old one goes on; a session whose cookie nobody has, ends after 30 minutes. Sign in again both times |
| K3 | After the step-up, before the act | The act has not happened. The step-up runs out |
| K4 | Act and use of the step-up (one transaction) | Both or none |
| K5 | Between the two halves of the end of a role | The role is gone. Only the answer what is still running is missing; the activity makes the second half, under the login app, until it is there |
| K6 | Clean-up between two goals of an order | Goes on at the next item; result as without a kill |
| K7 | Clean-up after the database, before the adapter | Asks the adapter again; `deleted` twice is fine |
| K8 | Sealer in the middle | No part of the batch. Next run takes the same rows |
| K9 | Export before the file is complete | No file can be fetched; the export starts again |
| K10 | Provider away | Nobody new gets in, no step-up. Living sessions go on, stopping always works |
| K11 | Database away | 503. No request is ever answered from memory |

## 12. The independent tests: what a person from outside must do (Q-292)

The blueprint says it itself (line 1211): a founder "cannot truthfully claim enterprise readiness solely from self-testing". Our reviewer agent is not the builder, but it is part of this project, is an agent like the builders and works on our instructions. **That is a second reader, not an independent test.**

| | Needed |
|---|---|
| **Who** | A named human who did not design, build or review Revenue OS, does not work for its owner, and has shown experience with web, API and PostgreSQL security. They may use tools, also AI, but they answer for the result with their name |
| **Agreement** | Written order: scope, permission to attack, confidentiality, what happens to findings. The owner signs; it probably costs money, and spending is not authorised today |
| **What they get** | One fixed commit; an own copy on their own computer with invented data; accounts for each role in two tenants; both sides of the fake provider; the threat model, the role catalogue, this design with its limits; our own test results, after they have made their plan |
| **What they test** | (1) *Isolation:* own attempts through API, files, jobs and direct SQL with each program role. (2) *SSRF:* the egress package and every value that could become an address. (3) *Injection:* SQL, log, headers, page; hidden orders in documents, replies, names from the provider and request fields, with own variants. (4) Sign-in and step-up. **All of it for S09a and S09b:** also exports, downloads, requests, rules, the clean-up and the auditor login |
| **What does not count** | Running our tests again. Reading only. Findings that we rated down ourselves |
| **Result** | Their own report with date, commit, methods, what was *not* tested, findings with severity. It goes into the evidence folder unchanged. After corrections they test again |
| **When** | On a fixed commit after S09b. **The exit of the blueprint row is claimed only after both parts were tested** (decided by the orchestrator). The gate of S09a says "tested by us only". If the owner wants an early look at S09a, it saves time later but replaces nothing |
| **Passed when** | No open critical or high finding (B line 1303), every foreign record read or changed counts as critical, and the owner has read the report |

It is smaller than the penetration test of H6, which needs a running staging environment (S10). One person can do both later; it does not save this one.

**What we do before:** all of §14, a rehearsal with a planted fault that the reviewer must find, and a package so that the tester loses no day with setting up.

## 13. Negative cases

| ID | Case | Expected |
|---|---|---|
| N9-01 | ID token: each hostile form of §10 | No session, same page, reason only in the log |
| N9-02 | `state` missing, wrong, used, older than 10 minutes, from another browser | No session |
| N9-03 | Answer of provider A in an attempt for provider B; same subject at both | No session; two different users |
| N9-04 | Token contains roles, a tenant, `platform_sre` | Ignored |
| N9-05 | Unknown organisation code; closed connection | Same page |
| N9-06 | Return path to another site, `//`, encoded | Start page |
| N9-07 | New person signs in; 101st waiting person | No role, every `/v1` route 403; refused |
| N9-08 | E-mail equal to that of an existing user, other subject | A new user without a role |
| N9-09 | Session cookie from before the sign-in is used after it | 401 |
| N9-10 | Token of the provider sent as `Authorization` | 403, as in C3 |
| N9-11 | Page load from another site to every route but the callback | As in C3 |
| N9-12 | Role ended between two requests; user ended; all sessions ended | Next request 403, 401, 401 |
| N9-13 | **Role of the maker ended while a tool call, model run or send waits** | No effect. After a tool call or model run the goal is `blocked`, after a send the action; reason `requester_not_permitted`. Two such sends of one goal at once: no deadlock |
| N9-14 | Role of the approver ended after the approval, before the send | Not sent |
| N9-15 | Role given later to the maker of an old goal | Old goal gets nothing more |
| N9-16 | Goal from before S09 whose maker is unknown, also made with a synthetic token | Blocked, never let through |
| N9-17 | Synthetic token: tenant role that the person does not have, or no more; unknown person; fewer roles than in the table; `platform_sre`, `agent` | 401; 401; works with the fewer ones; 403 as today |
| N9-18 | Role ended while 16 and 32 effects of this person run, by the program and by direct SQL | The end is stored at once. No effect that begins later goes through; settled within 1 s after the last earlier transaction, also while the person goes on in another role. **Without the gate this test must turn red** |
| N9-19 | Three supervisors: A ends B while B ends A | One goes through; the other is refused, because the one who acts is no supervisor any more |
| N9-20 | Each act of §6.1 without step-up; with one for another object, person, session, act; 301 s old, also with an invented `created_at`; **used twice, one after the other and at once with a barrier;** by API and by direct SQL | Refused by API and database (another living session of the same person: by the API) |
| N9-21 | Object changed after the step-up | Refused |
| N9-22 | Step-up as another person; without `acr`; `auth_time` from before | Refused; first case also ends the session |
| N9-23 | `test_step_up` after migration 0010 | Refused by the database |
| N9-24 | Supervisor gives themselves a role; ends the last supervisor; gives `platform_sre` | Refused |
| N9-25 | Two supervisors, the only ones, end each other at once, 200 rounds, by the program and by direct SQL; both ends in one INSERT | One is left, every time |
| N9-26 | Step-up callback: in another browser; after the session has ended; same subject at another connection; attempt of a sign-in used as step-up and the other way round | No confirmation. No session made or ended |
| N9-27 | Two callbacks with one `state` at once | One goes on; the code is sent once |
| N9-28 | `iss` missing although the connection sends it; answer as form post | Refused |
| N9-29 | `exp` 61 s ago; `iat` 61 s ahead; life longer than an hour; `auth_time` 5 hours ago at a sign-in, and at a step-up | Refused; refused; refused; **accepted**; refused |
| N9-30 | Egress: metadata, loopback, private, link-local, `0x7f.1`, `::ffff:10.0.0.1`, a name with one public and one private answer, a second answer after the check, redirect, large, slow, `HTTPS_PROXY` set | No connection, seen at the connector |
| N9-31 | Another package imports the egress package or a network library | Scan red |
| N9-32 | `alg` differs from the connection; RSA key for ES256; key with `use = enc`; two keys with one `kid`; ES256 signature in DER, with 63 and 65 bytes; exponent 3 | Refused |
| N9-33 | Each program role writes or changes `identity_connections` | Refused: no right |
| N9-34 | Step-up callback: reads its session through the attempt; the same with an attempt of a sign-in, an old one, or another session ID set by the program | Found; no row each time |
| N9-35 | Sign-in while an old session exists, started from our page and from a link on another site; a copy of the old cookie afterwards | Old session ended both times; 401 |
| N9-36 | `finish` without the sign-in cookie, from another site or browser, after 61 s; person ended between callback and `finish`; **twice, one after the other and at the same time, 200 rounds with a barrier** | No session; no session; **exactly one session, every time** |
| N9-37 | Role ended while a call to the mail provider or a model is running, transaction long committed | "N had already started", never "nothing is running", until each has a result |
| N9-38 | Two imports with the same people in different order; import and clean-up; two clean-ups; 200 rounds | No deadlock |
| N9-39 | One confirmation for 100 stops; a stop that came after the list; the list changed; the same list twice | 100 releases; goes on; refused; refused |
| N9-40 | Each cell of §8 | As stated there |
| N9-41 | New table, column, **payload field** or route without class, factory or entry; a name in an event payload; a free text in the input of a workflow | Build red |
| N9-42 | ID of tenant B in lists, cursors and filters; a sequence or function of another owner that a program role may use | Nothing foreign, same answer; build red |
| N9-50 | Retention without a rule; rule for audit; rule with a legal basis; `data_kind = 'real'` | Nothing deleted and reported; refused; refused; refused |
| N9-51 | Clean-up role changes a row that is in no approved order; makes an order | Refused by the database |
| N9-52 | Erasing a goal that still runs, has an open send or model call | Waits |
| N9-53 | Company or document that a second, living goal uses | Stays until that goal ends |
| N9-54 | Marked name in goal, document, message, reply, request; then erased | In no table, file of the fakes, log or workflow history. Only at the places that §9.4 names |
| N9-55 | Answer or reply arrives after the erasure | Does not bring the content back; reply is held as in S08 |
| N9-56 | Erased contact is imported again | Refused |
| N9-57 | Adapter cannot delete | Shown as `not_supported`, request not simply "done" |
| N9-58 | Rule without step-up; 0 days; shortened, then the daily step; the old rule entered again on day 3 | Refused; refused; nothing erased for 7 days, reported; the shorter one never counts |
| N9-60 | Record changed, removed, inserted, two swapped, by the superuser | `verify` names the first wrong number |
| N9-61 | Whole chain recomputed by the superuser | Chain alone does not notice; the file outside does |
| N9-62 | Record committed late, with an earlier time | Sealed in the next run |
| N9-63 | Record table gets a new column; old export and old chain are checked | Still right |
| N9-70 | Export: owner role, other tenant, 93 days, second at the same time, second person, 4th download, after 24 h | Refused |
| N9-71 | Export contains a marked goal text, address or foreign record | Never |
| N9-72 | Name of a user is `=HYPERLINK(…)`, contains line breaks or `</script>` | Letters only, in file, page and log |
| N9-73 | Name or e-mail from the provider is an order to a model | In no input of a model |
| N9-74 | 1,000 starts with the code of tenant A | Tenant B signs in as usual; old attempts are gone after a day |
| N9-75 | A role is given | Other supervisors and owners see it; without the confirmation "no other account" it is refused |
| N9-80 | `revenueos-web` with profile `staging`, or fake provider outside `local` and `test` | Does not start |
| N9-81 | `enter-supervisor` while an active supervisor exists; an empty `given_by` by direct SQL, as the migration login and as the approver login | Refused each time, by command and by database; nothing stored |
| N9-82 | Two such commands at once for two people, 200 rounds with a barrier; one while the connection of the last supervisor is being closed | One enters, the other is refused. Never two |
| N9-83 | A supervisor whose **role** was ended is entered again when nobody else is there; one whose **user** was ended; an ended supervisor signs in after a new one was entered | Entered, as a new row; refused with `user_ended`; no right comes back |
| N9-84 | Suspended tenant; user of another tenant; user who never signed in; user of a closed connection; no reason, no name | Refused, with the reason; nothing stored |
| N9-85 | After the command: a stop is still pressed; the new supervisor releases it without step-up; with it | Still pressed; refused; released |
| N9-86 | The line for everybody is missing on one page; the command killed before and after its commit | Test red; nothing stored, or everything |
| N9-87 | `new-session-secret` while `revenueos-web` runs; killed between database and file; then an old cookie, an open sign-in, an open step-up | Refused; run again, same result; 401, no session, no confirmation |
| N9-88 | Name erased: of a person who has not ended; of an ended one while 16 effects of colleagues hold their rows in `user_locks` | Refused by the function; erased at once, without waiting |
| N9-89 | Every login × the 16 functions that take an advisory lock; a right on `effect_lock` in `tenant_locks`, `platform_lock` or `user_locks` without the shared form, and the other way round; the session form for `revenueos_app` | Exactly the table in §4.2; build red; refused |
| N9-90 | Two sealers of one tenant at once, 200 rounds; sealer and export at once | One chain without gap or double number |
| N9-91 | `role_end_locks` without a row for the tenant; its column set to another value; an end while 16 effects hold the row in `tenant_locks` shared | End refused; refused by CHECK; the end does not wait |
| N9-92 | **Taken over: app, sender, inbound and the clean-up login each hold everything they can lock, in the strongest form** (gates, `tenant_locks`, `user_locks`, a goal), without end. Meanwhile a role ends, a person ends, a supervisor's role ends | All three stored within 1 s; the next effect is refused; only the settlement waits, is repeated, and the finding names the holder. *Planted fault: UPDATE on one column of `users` granted to the sender* |
| N9-93 | The same with the login approver holding `role_end_locks` | The end of a role `reviewer` is stored at once; the end of a supervisor or a person ends with a clear message after 5 s, nothing stored; a tenant stop is stored at once |
| N9-94 | No program login has UPDATE, DELETE, TRUNCATE or MAINTAIN on a parent of a protective table; compared with the live catalogue, columns too | Build red if one has. *Planted fault: each of the four, once* |
| N9-95 | Clean-up login: UPDATE, DELETE, `LOCK TABLE` on every table; its functions with an ID that is not in the order, an order without approval, a rule that a newer one has replaced, the same item twice, a person who has not ended | Refused; nothing changed, each time |
| N9-96 | End of a role `reviewer` by A while B ends A's role as supervisor, 200 rounds | Both stored, no wait; no supervisor less than one |

## 14. Test list (proposal)

The binding list is written by the security reviewer before code. Marks as in S04: GATE, EXIT, MUT, KILL. EXIT counts for S09a and S09b together (§12).

| ID | Marks | Proves | Layer |
|---|---|---|---|
| S09-SEC-01 | EXIT MUT | Sign-in against the hostile provider (N9-01 to -11, -26 to -29, -32, -34 to -36, -74) | e2e, race |
| S09-SEC-02 | MUT | Nothing of a token alone gives a right, on both ways in (N9-04, -07, -08, -17) | e2e |
| S09-SEC-03 | EXIT MUT | Taking away works with the next request (N9-12, -87); SEC-034, first half | race |
| S09-SEC-04 | EXIT MUT KILL | Rights at the effect (N9-13 to -16, -18, -37), measured under load; **an end waits for no other program (N9-92);** **one planted fault merges lock and read into one statement and must turn red under a barrier**; SEC-034, second half | race, failure |
| S09-SEC-05 | EXIT MUT | Step-up bound and used once, in API and database, for each act of §6.1 (N9-20 to -23, -26, -39, -85) | race, integration |
| S09-SEC-06 | EXIT MUT | Roles; never without a supervisor (N9-19, -24, -25, -75, -81 to -84, -91, **-93, -96**); tenant part of SEC-042 | race, integration |
| S09-SEC-07 | EXIT MUT | Egress rules, and nobody but the operator sets an address (N9-30, -33); SEC-041 as far as a client exists | unit, integration |
| S09-SEC-08 | GATE | One outgoing place, no provider, no key in the tree (N9-31, -80) | CI |
| S09-SEC-09 | EXIT MUT | **Tables × roles × operations (N9-40)** | integration |
| S09-SEC-10 | EXIT MUT | **Routes, lists, jobs, files, pools (N9-40, -42)** | e2e |
| S09-SEC-11 | GATE MUT | Nothing can be forgotten (N9-41); rights equal the catalogue, also the columns that I1 reads (§6.1) and the advisory locks (N9-89); **R1 (N9-94)** | CI, integration |
| S09-SEC-12 | EXIT MUT | Injection: SQL, log, header, page and hidden orders at **all** text inputs of S01 to S09, 100 and more variants (with N9-72, -73) | e2e |
| S09-SEC-13 | MUT | No period, no deletion; a shorter one only with step-up and after the wait (N9-50, -58) | integration |
| S09-SEC-14 | MUT KILL | Clean-up only by order and only through its functions (N9-38, -51 to -53, -88, **-95**, K6, K7) | failure |
| S09-SEC-15 | MUT | A person's request from start to end with a marked name (N9-54 to -57) | e2e |
| S09-SEC-16 | MUT KILL | Chain (N9-60 to -63, -90, K8) | integration |
| S09-SEC-17 | MUT KILL | Export (N9-70, -71, K9) | e2e |
| S09-SEC-18 | – | Screens: sign-in, waiting, step-up and back to the same card, "Deleted on", the line about an entered supervisor (N9-86), keyboard, axe | e2e |
| S09-SEC-19 | GATE | Suites and gates of S01 to S08 still pass **with unchanged expected values;** only fixtures got rows (§5.4); all paths of the lock list at once without a deadlock; old histories replay | CI, race |
| S09-SEC-20 | KILL | K1 to K5, K10, K11, and the two operator commands (N9-86, -87) | failure |
| **S09-SEC-21** | **EXIT** | **Report of the outside tester on S09a and S09b (§12). BLOCKED until a person has done it; no run of ours can turn it green** | human |

SEC-042 for break-glass and the admin plane, SEC-046 for signed links: deferred, with their reason, not passed.

**Demo `make demo-s09`:** two tenants with a provider each. A new person signs in and can do nothing; a supervisor gives a role. One approval with step-up; the same step-up a second time is refused. A role is taken away while a goal runs: the goal stops. A contact asks to be erased; search, decision, erasure, proof. An export is made, checked, one record is changed by hand, and the check finds it. Expected values are written by hand.

## 15. Privacy (for the data map of S09)

| Data | Class | Where | Period |
|---|---|---|---|
| Name, e-mail, subject of a user | Personal | `users` | Rule `member`; none set. The S00 map proposed 90 days after the end; that is a proposal, not a default |
| Sessions, step-ups | Personal (behaviour) | `sessions`, `step_up_confirmations` | Rule `session` |
| Records with the ID of a user | Personal, probably also after erasure (Q-297) | Record tables | None. Never deleted for now (D-23) |
| Request of a person | Restricted | `privacy_requests` | Open. Holds no text and no name |
| Name and reason typed by the operator who entered a supervisor | Personal | `operator_role_entries` | Open |
| Export | Restricted | `export_files` | 24 hours for the bytes (technical value) |
| Identity provider as processor | – | None in S09 | A new row and a contract with the first real one |

IP addresses and browser names are **not** stored. They would help to find misuse; whether they may be kept is asked before a real environment.

## 16. Work packages

One owner per file. No code before the S08 gate is signed. **S09a:** F0 to F6, the parts of F9 to F12 about people and sign-in, and the checks of F1 (catalogue, payloads, histories). **S09b:** F7, F8 and the rest. Paths of S07 and S08 as in their drafts.

| ID | Content | Owned paths | Needs |
|---|---|---|---|
| **FS** | **Reading the standards of appendix B,** by a person or agent who can open them. Each question gets an answer with document and section | `docs/security/S09_STANDARDS_CHECK.md` | **Before any code** |
| F0 | Rulings, IDs, ADRs "identity and session", "records and erasing", dated addition to adr-006, data map, capability rows; **letter and package for the outside tester (§12), first of all** | `docs/decisions/S09-*`, `docs/architecture/{ADR_QUESTIONS.md,S09_*.md,adr-0NN-*}`, `docs/security/{PRIVACY_DATA_MAP_S09,CAPABILITY_POLICY,INDEPENDENT_TEST_BRIEF}.md` | Q-291 to Q-315, Q-317 |
| F1 | Contract 0.12.0: acts, step-up, orders, chain form, export file, erasure catalogue; schemas, vectors; CI checks for rule 10, payload fields and workflow types | `packages/contracts/src/revenueos_contracts/{identity,governance,erasure,exports}.py` and tests, rows in `events.py`, `columns.py`; `docs/contracts/**` | F0 |
| F2 | Migration 0010, for S09b 0011, triggers I1 to I3, roles, catalogue, seed | `packages/persistence/**`, `infra/local/s09-operator.sh`, `tests/ci/check_{migrations,one_writer}.py` | F1; **merge only with the owner's review (Q-293)** |
| F3 | Egress | `packages/egress/**`, `tests/ci/check_{no_outbound,imports}.py` | F1 |
| F4 | Token checker, flow, sessions, step-up | `packages/identity/**`, `apps/web-server/src/revenueos_web/{session,people,start_checks}.py` | F2, F3 |
| F5 | Fake provider | `tests/tools/idp/**` | F1 |
| F6 | Rights at the effect | `packages/persistence/.../effect_guard.py` (**with F2's owner**), `packages/policy/**`, the condition in S07's sender **with its owner** | F2 |
| F7 | Seal, export, verify | `packages/audit/**`, command in `apps/workers` | F2 |
| F8 | Retention, search, orders, clean-up; `delete_for` in both fakes **with their owners** | `packages/privacy/**`, `apps/workers/src/revenueos_workers/{purge,monitor}.py`, one new activity file in `packages/orchestrator` | F2 |
| F9 | Routes: people and roles, requests, exports, rules | `apps/api/src/revenueos_api/{members,privacy,exports}.py`, rows in `app.py`, `capabilities.py` | F4, F7, F8 |
| F10 | Screens | `apps/web/src/{signin,members,governance}/**` | F9 |
| F11 | Suites of §8 and tests of §14 (QA, not the builders) | `tests/{security,acceptance,failure_injection}/**` | Reviewer's list; F2 to F9 |
| F12 | Demo, stack, make targets, CI, runbooks | `infra/local/demo-s09.sh`, `Makefile`, `.github/workflows/ci.yml`, `docs/runbooks/{DATA_RIGHTS,TENANT_ISOLATION_INCIDENT,S09_LOCAL_UPGRADE}.md` | F4 to F9 |
| – | Security list before code; review with planted faults (never a builder) | `docs/security/S09_SECURITY_TEST_LIST.md`, `docs/evidence/S09_SECURITY_REVIEW.md` | – |
| – | **Outside test** | `docs/evidence/s09_independent/**`, written by the tester | Fixed commit after F11 |

Order for S09a: FS, F0 → F1 → F2, F3, F5 → F4, F6 → F9 to F12 (part a) → review → gate `docs/evidence/S09A_GATE.md`, which claims no exit. For S09b: F1, F2 (0011) → F7, F8 → F9 to F12 (part b) → **outside test of both** → corrections → second outside look → gate `docs/evidence/S09_GATE.md` with the exit.

**Why two parts** (taken over by the orchestrator; Q-315): sign-in, rights and isolation are what everything else rests on. Chain, export, retention and requests are asked for by the blueprint row and needed before real data, but they can be built on a quiet base.

## 17. Where the sources differ, and what touches S07 and S08

| Source | Here | Why |
|---|---|---|
| B row S09: "Production OIDC", "staging baseline" | Adapter with a local fake; no staging | `DEPLOYMENT_PROFILES.md`: staging S10, CI without secrets until S09. Task (Q-302) |
| B §3.3: staging has "real OIDC"; R: treat S09 as first non-local deployment | S09 is none. So the rows "first non-local deployment" stay due in S10 | Same |
| R 03 §4.9: revocation, admin plane, signed links in S09 | Admin plane and links left out | Not in the row, not for the exit (Q-303, Q-310) |
| R 03: keys through an allowlist, issuer per tenant | Same, and no discovery | Fewer addresses that come from outside |
| Threat model §4.2: tenant from the token, checked against membership | Tenant from the connection | Stronger: the token cannot name one. The synthetic token still names its tenant, as before; its roles are compared (§5.4) |
| Q-28: audit export only in the admin plane | In the workspace, for supervisor and security, with step-up | No admin plane (Q-313, owner) |
| B §10.1: "ETag/expected-version" | Row version, as today | – |
| S00 map: periods as proposals | No default anywhere | Task |
| **S07 v0.2.6 and S08 v0.3** are not changed by this design. S09 needs from them: `step_up_confirmations` and `confirmation_id` as S07 has them; the writer changes from the approver to the identity login, the approver keeps SELECT for D2; a condition 10 in D1; the reason `requester_not_permitted` on the sender's list; the first permission of a person does not cover answers (S07 D1.6), so nothing in S09 may widen it; `protection_settlements`, to whose kinds S09 adds two (`role_end`, `user_end`); content columns that may become NULL although `content_sha256` has a CHECK; `delete_for` in both fakes; an import that refuses an erased hash | The author of S07 has no objection to what touches the step-up, D1, the lock list and the rights to advisory locks. The rest is 0010's and 0011's work | – |
| S10 v0.1 §20.1, E6 to E11 | Taken in: more columns for the auditor (§4.2), chain after a restore (§9.3), one command for sessions and secret (§5.2), an end of the last supervisor goes to a person (I2), orders from the outside list and classes for new tables (§9.2) | S09 only leaves room for them. S10 builds them with a review of its own; neither draft is ratified |

## 18. Risks

| Risk | What limits it | What stays |
|---|---|---|
| **No outside tester, or late** | Asked for first (F0) | The gate waits. No way around it |
| **"Deleted" is believed to be complete** | Catalogue, marked name through all stores, open list in §9.4 | Names in free text with another spelling; hashes; copies outside |
| Own token checker has a mistake | Narrow, vectors, hostile fake, outside tester, standards read before code | Q-305 |
| **The flow is built on what we remember of the standards** | Appendix B, package FS | Nobody here has opened one |
| Ending a role in two halves: somebody reads "Removed" as "nothing goes out any more" | Four different messages with a count (§7) | What had already started goes out |
| An old session is still good until the last step of a new sign-in | At most about a minute (§5.2) | If the browser has lost the old cookie: until its time is over, or "End all sessions" |
| Old suites need rows for their invented people; somebody makes them green by loosening the rule | Only fixtures may change; separate look by the reviewer | – |
| The fake is kinder than a real provider | Hostile modes | Missing `acr` or `auth_time` at a real one makes step-up impossible; to be asked before choosing one |
| **Whoever holds the operator command decides who can release a stop,** approve and give roles in a tenant without a supervisor. They could enter a second account of their own | Only when nobody else is there; reason and name stored; everybody in the tenant sees it; a release still needs that person's own sign-in and second factor | The typed name is not checked, and whoever controls the computer can close a connection first and so make the condition true. Q-317; A-13 |
| **A tenant whose only supervisor has left the firm without handing over stays stopped** | Two supervisors from the start (a recommendation, not checked) | No command changes it (§5.6, Q-317) |
| A taken-over app login holds a gate without end | Lock list, rule 14; every end and every stop is stored all the same | An operator must end that session |
| A taken-over approver login keeps ends of supervisors out | §4.2 (5) | The same |
| Taken-over `revenueos-web` can do everything a person can | Honest limit (1) in §4.2 | An own process for sign-in and approval must be weighed before H6 |
| Chain is taken for protection against the operator | §9.3 | S10 |
| More rules make goals stop when people leave | Clear reason, monitor | Work for the customer |
| Large stage: 14 packages on four drafts | Two parts | Rework |

## 19. Not checked

- **I ran nothing.** The reviewer tried triggers and locks on small tables (P1 to P5). **Tried by the reviewer in the last reading** (`REVIEW3.md`, models): the lock list as a whole, the end of a role in two halves with the user gate, the last supervisor. **Tried in the look at v0.3** (§6 there): the second way to name a session, the look into `pg_locks`, the order of contacts, the lock for the last supervisor as a row, the rights to advisory locks, the second half of a *stop* under the login app. **Tried by nobody:** `POST /session/finish`, the row for the sealer, the second half of a *role end* under the login app, the clean-up functions, an end without the lock of I2, `user_locks`, the two operator commands, one confirmation for many stops, the unique keys per act, `goal_resumes`, the wait for a shorter rule, a browser, a flow. Above all (U): policies that show one named row; triggers I1 to I3; the share lock on `user_locks` under load; NULL with CHECK on filled tables; cookie behaviour between `localhost` and `127.0.0.1` in Safari and Chrome; the connection to a checked address with certificate check from the standard library.
- S05 to S08 were read as drafts, S08 is my own; S07 only by its differences from v0.1 and at the seam. S06b only for its table names. The code of C3 is not merged.
- **No standard and no document of a provider was opened,** neither by me nor by the reviewer, whose network refused the sites. What is said about OIDC, OAuth, PKCE, signatures and cookies is general knowledge: appendix B.
- All numbers (5 minutes, 60 s, 10 minutes, 1 hour, 7 days of waiting, 92 days, 24 hours, 20 MB, 100 waiting people) are proposals.
- The erasure catalogue was not written column by column. Examples come from the data maps S00, S04, S05 and the S07 and S08 designs.
- The law: no lawyer has seen this.

## Appendix A: answers to the review (`REVIEW_S09.md`, findings 1 to 23)

"Decided" = by the orchestrator, open to the owner's objection.

| No. | Answer | Where |
|---|---|---|
| **1** high: I1 cannot be built with these rights | Accepted. Table act, login, table, reads; named columns, never `session_hash`; no owner-rights function. Only two logins need it: approver, and app for the resume. A resume had no table of its own, so `goal_resumes` is new | §6.1, §4.2 |
| **2** high: step-up attempt not bound | Accepted: four columns in the attempt with a CHECK, values only from there, same connection and subject, no session made or ended. **Not accepted: that the callback must carry the session cookie** (1 below) | §4.1, §6.2, N9-26 |
| **3** one use | Accepted: a UNIQUE key per table of an act, purpose in the foreign key. The log's column is not unique any more | §4.1, §6.1, N9-20 |
| **4** high: roles in a second statement; the ender's lock | First half accepted, word for word as in `effect_guard.py`, with a planted fault. **Second half solved in another way:** the end does not wait for the lock, it is committed first (2 below) | §7, N9-13, -18, S09-SEC-04 |
| **5** last supervisor | Accepted, EXIT, with the reviewer's second form (an advisory lock per tenant), and the person who acts is checked too (3 below) | I2, N9-19, -25 |
| **6** retention rule | Accepted, decided: step-up, more than 0 days, a shorter rule waits. Also the *first* rule waits, because it goes from "never" to a number | §9.2, §6.1, N9-58 |
| **7** lock list | Accepted, decided: one list with the S05 lock; the end of a role touches no goal; a name is erased alone. The order was compared by the author of S07; that author's points are worked in | `LOCK_ORDER_S04_S09.md`, §7 |
| **8** synthetic path | Form (a), decided. Read as: the three *tenant* roles must be a subset (4 below) | §5.4, N9-17 |
| **9** outside test for S09b | Accepted, decided: the exit only after both. The cheap checks are in S09a | §12, §16, §9.2 |
| **10** time rules | Accepted, as inequalities. No upper limit for `auth_time` at a sign-in | §5.2, N9-29 |
| **11** own checker | All five conditions | §5.2, N9-32 |
| **12** use up the attempt first | Accepted | §5.2 step 1, N9-27 |
| **13** `iss`, query only | Accepted | §4.1, §5.1, §5.2, N9-28 |
| **14** PKCE and HMAC secret | Accepted: one secret in a file, three labels | §5.2 |
| **15** times set by the database | Accepted: a trigger sets `created_at`; no "valid until" at all | §4.1 |
| **16** payloads, column list | Accepted | §9.2, §9.3, N9-41, -63 |
| **17** histories | Accepted as a rule with a CI check | §9.4, N9-41 |
| **18** second account | Accepted: shown to others, stored confirmation. It does not prevent it; Q-300 stays open | §5.2, N9-75 |
| **19** sign-in start | Accepted: limit per connection; attempts deleted after a day | §5.1, N9-74 |
| **20** isolation suites | Accepted | §8, N9-33, -42 |
| **21** names from the provider | Accepted | N9-73 |
| **22** which login reads the session | Accepted, but in two reads, not one (5 below) | §5.4 |
| **23** found right | Noted. The cookie point is the reason for the first item below | – |

**Where I think the reviewer is wrong, and why**

1. **Finding 2, "the request's session cookie hashes to that session".** It cannot: the session cookie is `SameSite=Strict`, and the callback is a navigation from another site. Every step-up would fail, or somebody would loosen the cookie. The binding comes from the attempt, the `Lax` cookie and the session check at the act (§6.2). What cookies do here is general knowledge too (appendix B).
2. **Finding 4 (b), an exclusive lock on `users` before the end is stored.** For stops the S07 review showed that such a lock can wait without end, because new shared ones overtake it (F-15). A busy person's right would then not go away. So the end is committed first and the lock comes after it. The reviewer's case, "removed" on the screen while a send still goes out, is met by the message: it says when nothing is running any more. The lock is `FOR NO KEY UPDATE`; `FOR UPDATE` would also stop every insert that points to this person (F-19).
3. **Finding 5, counting alone is not enough.** With a third supervisor, two could still end each other, and one of them would act without a right. So the one who acts is checked under the same lock (N9-19).
4. **Finding 8, "roles that are not a subset".** Taken literally, a token with `platform_sre` or `agent` could never pass, because the table may not hold these names. The existing tests expect 403 there. The rule is for the three tenant roles.
5. **Finding 22, "one statement is right".** The login does not know the tenant before it has read the session, and the policies on users and roles need it. Two reads in one transaction; the second is only newer.

**New in v0.2, not in the review:** S07's v0.2 has a table for confirmations; S09 uses it instead of a second one. `users.state` is gone: rows in `user_ends` say the same. The person who chose a step (S08) must still have a right at the send. A send without a right blocks its action, not the goal (from the author of S07).

## Appendix B: standards that must be read before any code (package FS)

**All of this is unchecked.** The reviewer's network refused `openid.net`, `www.rfc-editor.org` and `datatracker.ietf.org`; I have not opened them either. A person or agent with access answers each line with document and section. Until then no code starts.

| Document | Question | Used in |
|---|---|---|
| OpenID Connect Core | Is `auth_time` required when `max_age` is sent? What does `max_age=0` demand of the provider? | §5.2, §6.2 |
| The same | How is a certain `acr` *demanded*, not only wished for, and what may the provider answer if it cannot? | §6.2 |
| The same | The full list of checks of an ID token in the code flow; rules for `aud` with several entries and for `azp`; may the signature check be left out in some cases (we never do) | §5.2 |
| RFC 6749, RFC 9700 | Which parameters must be equal at both steps; form of the client secret; what else the present advice demands of a server-side client | §5.1, §5.2 |
| RFC 7636 | Length and letters of the PKCE secret; that a provider must refuse a missing one | §5.2, §10 |
| RFC 9207 | Name and rule for `iss` in the answer | §5.2 step 1 |
| RFC 8414 | Whether leaving out the discovery document breaks a duty (we take fixed addresses) | §5.3 |
| RFC 7518 | Form of an ES256 signature; limits for RSA keys | §5.2 |
| RFC 8725 | What the advice for signed tokens demands beyond our table (`typ`, for example) | §5.2 |
| Cookie standard (RFC 6265 and its successor) and the documents of the browsers | `Strict` and `Lax` at a navigation from another site, at a redirect and at a form post; are ports the same site? Safari on the iPhone too | §5.1, §6.2 |
| Wycheproof | Are the sets available, with which licence and hash? | §5.2 |

## Appendix C: answers to the last reading (`REVIEW3.md`)

| Finding | Answer | Where |
|---|---|---|
| **H-03** the callback cannot see its session | Accepted: a second way to name it. The database takes the ID from the attempt; the program does not hand it over | §4.2, N9-34 |
| **H-04** the old session cannot be ended in the callback | Accepted, **solved in another way** (below) | §5.1, §5.2, N9-35, -36, K2 |
| **H-05** "nothing is running" was not true | Accepted: `settled` and `started_and_open`, four messages | §7, N9-37 |
| **H-06** second half without end | Accepted: user gate, first commit, then wait. The names follow S04 | §7, lock list rule 5, N9-18 |
| **H-07** contacts without a place | Accepted: place 4a | §7, §9.2, §9.5, N9-38 |
| **H-08** many stops | Accepted: one confirmation over a list, built by S07 | §6.1, N9-39 |
| **H-09** | S08's | S08 v0.2.2 |
| Subset rule (finding 8) | Confirmed by the orchestrator: only the three tenant roles; `platform_sre` and `agent` keep their 403 | §5.4 |

**H-04, where I differ.** The reviewer wants `GET /session/start` to remember the old session. That fails for every sign-in that starts from a link on another site, for example in a mail, and a customer gets the organisation code as a link. So the old session is ended at the next request that carries both cookies, and the new session is made only there. One way for all cases, and no new session exists before the old one has ended.

## Appendix D: answers to the look at v0.3 (`REVIEW3.md` §6), and what else is new in v0.4

| Point | Answer | Where |
|---|---|---|
| §6.2 `finished_at` | Accepted: one conditional `UPDATE`, the first statement of the transaction | §5.2 step 5, N9-36 |
| §6.3 details of the look into `pg_locks`; release rows in one transaction | S07's; S09 points there | §6.1, §7 |
| §6.5, condition 1: owner only the exclusive form | Accepted. I know no path that needs the other one | §4.2 |
| Condition 2: time limits do not bind a taken-over login | Accepted and written down as a limit | §4.2 (4), §18, lock list rule 14 |
| Condition 3: 5010 as a row in a table of its own | Accepted. The trigger takes it itself, so I2 no longer looks into `pg_locks` | §4.1, I2, N9-18, -25, -91 |
| Condition 4: inbound loses the shared form and the right on `users` together | Accepted, **and a little more:** also SELECT on `users`, roles and ends. I found no path of S08 that reads them | §4.2, N9-89 |
| Condition 5: second halves under the login app | Accepted | §4.2, §7, K5 |
| 5009 as a row; erasing a name without a gate | Accepted. The database asks for a row in `user_ends` first | §9.2, §9.3, N9-88, -90 |
| Order of the coordinator: operator command for a supervisor | Taken in. "Replace" stands only as a proposal | §5.6, N9-81 to -86, Q-317 |
| Seams of S10, E6 to E11 | Taken in, as room for S10 | §17 |

**The rights in §4.2 are a proposal for the owner (Q-293).** The answer of the security reviewer is a review answer, no approval.

**v0.4.1 (2026-12-31).** Since the ruling on D-54 the inbound worker passes the tenant gate (S08 §9). So the row "condition 4" above counts for `users` only; for `tenants` the inbound login has the shared form again.

## Appendix E: what changed from v0.4.1 to v0.5

| Source | Change | Where |
|---|---|---|
| **SR-154, way A for users** (security reviewer; accepted by the orchestrator) | `user_locks` instead of `users.effect_lock`; no program login may update `users` | §4.1, §4.2, §7 |
| **SR-154, R1** | All foreign keys of the end of a role checked: two parents did not fit (`users`, `tenants`), both fit now | Table in §7, N9-94 |
| **SR-154, R2** | The second half is a row in S07's `protection_settlements` and is repeated by an activity until it is there | §7, K5, N9-92 |
| **Found while checking** | The first half was not free: it waits for `role_end_locks`, which the approver login can hold. Now only ends of supervisors and of whole persons take that lock; the rest is a limit, written down | I2, §4.2 (5), N9-93, -96 |
| **SR-155** | The clean-up login calls functions that check the order themselves. The identity login loses DELETE on old attempts | §4.2, §9.2, N9-95 |
| Follows from it | Erasing a name waits for no effect any more; the exception in the lock list is gone | §9.2, N9-88 |
| S08 v0.3 (P-13) | A request for erasure reaches answers that were never worked on | §9.5 |

**Nothing of this version was run.** What appendix D says about "erasing a name without a gate" and about the row lock on `users` is replaced by this.
