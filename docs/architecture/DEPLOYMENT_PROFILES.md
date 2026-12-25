# Deployment Profiles — local → CI → staging → pilot → production

**Status:** PROPOSAL (S00). Nothing in this document has been provisioned or tested in any cloud.
**Sources:** master blueprint §3.3 (deployment profiles), §4 (toolchain), §11.6 (operational security),
§13 (production topology and reliability), §15.4 (local prerequisites and `make` contract), §16 (stages and sprints),
§22 (OPEN-03, OPEN-04, OPEN-09, OPEN-10, OPEN-12).
**Owner:** SRE/Platform agent. **Reviewer required:** Security reviewer and Architecture reviewer (not the author).
**Human decisions required:** every item marked `OWNER DECISION REQUIRED`.

Numbers here (RPO, RTO, SLOs, retention) are **proposed targets, not measured or contracted guarantees**
(blueprint §13.3). No profile beyond `local` and `CI` may exist before its gate in §16/§17 is signed.

---

## 1. Profile summary

| Profile | Purpose | Earliest sprint / gate | Runtime | Data allowed | Real external effects |
|---|---|---|---|---|---|
| **local** | Developer and agent work | S00/S01 (now) | Docker Compose on a workstation (`infra/local/`) | Synthetic only | None. Mocks only |
| **CI** | Repeatable proof per PR | S01 (ROS-001) | Ephemeral GitHub Actions runner (or customer-approved CI) plus service containers | Synthetic only, generated per run | None. No cloud credentials before S10 |
| **staging** | Production-like rehearsal: deploy, restore, rollback, load, pen test | S10 (H6 gate) | Isolated AWS account; ECS Fargate, RDS PostgreSQL, S3, KMS, Secrets Manager, OTel; Terraform/OpenTofu | Synthetic only | Provider **sandboxes** only |
| **pilot** | Restricted live pilot with one contracted customer | S11 (H5 + H7, legal + security + SRE signed) | Production-grade account (same IaC modules as production), scaled down | Real customer data **only within the signed pilot scope** | Restricted. Named approver per action, contact policy enforced |
| **production** | Standard SaaS (pooled) and, by contract, enterprise silo | S12 (H8 signed release record) | AWS topology of §13.1, Multi-AZ | Real customer data within the contract and DPA | Yes, within signed scope and policy |

`production` has two tenancy variants (blueprint §3.3):

* **SaaS pooled:** shared compute, tenant-scoped RLS, per-tenant quotas, isolated tenant secrets and S3 prefixes or buckets.
* **Enterprise silo:** separate customer AWS account/VPC, database, Temporal namespace or deployment, and KMS keys
  where contracted (OPEN-09; not operationally live until S12). Shared control software must not bypass silo isolation (TB-07).

---

## 2. Per-profile detail

### 2.1 local

| Aspect | Rule |
|---|---|
| Components | PostgreSQL `17.12` (always on; digest-pinned via `mirror.gcr.io`); Temporal dev server (`workflow` profile, S03+); MinIO removed in ROS-001 (unverifiable image, Q-42 (ADR-PLAT-02)); mock model and adapters |
| Network | All ports bound to `127.0.0.1`. No inbound exposure, no tunnels |
| Identity | Local signed synthetic test principal (ROS-003). Not a substitute for OIDC/MFA |
| Secrets | `infra/local/.env` (git-ignored) holding obviously-fake placeholders; the committed `.env.example` uses only `example-*` values (the one placeholder form the secret scan allowlists). Three role-named DB URLs: `REVENUEOS_APP_DATABASE_URL`, `REVENUEOS_MIGRATION_DATABASE_URL`, `REVENUEOS_INSPECTOR_DATABASE_URL` (local/test only); the profile selects values, never names. No real API keys, including model keys (blueprint §15.4) |
| DB roles | Bootstrap superuser (entrypoint only), `revenueos_owner` (migrations), `revenueos_app` (runtime, not an owner, NOBYPASSRLS). The production role model starts here |
| May access | Local containers and package registries for dependency installation |
| May NOT access | Any AWS account, staging/pilot/production endpoints, real email/calendar/telephony, paid model APIs, customer data |
| Backups | None. Data persists in named volumes across `down`/restart. No reset command without the guards in `infra/local/README.md` |

### 2.2 CI

| Aspect | Rule |
|---|---|
| Components | Same pinned PostgreSQL image as local (service container or testcontainers) and the same `db/init` role model. Temporal test server from S03 |
| Network | Egress to package registries and image registries only |
| Identity | Synthetic principals generated per run |
| Secrets | **None** for S01–S09. From S10, short-lived GitHub OIDC → AWS role for the staging deploy job only, never available to PRs from forks or to test jobs |
| Required checks | `lint`, `typecheck`, `test`, `test-security`, dependency/secret scans (gitleaks, pip-audit/OSV, Trivy, Semgrep) as each lands; branch protection on `main` |
| May NOT | Deploy to pilot/production, call real providers, use paid model APIs, persist data beyond the run |
| Backups | Not applicable (ephemeral) |

### 2.3 staging

| Aspect | Rule |
|---|---|
| Account | Dedicated AWS account, isolated from pilot/production accounts (no peering to production data) |
| Components | CloudFront + WAF → ALB → ECS Fargate API (2+ AZs); independent ECS worker services per queue (§13.2); RDS PostgreSQL (Multi-AZ optional in staging) with PITR; private S3 with KMS and lifecycle; Secrets Manager; Temporal Cloud namespace **or** self-hosted (OPEN-04 ADR at S10); OTel collector with metrics, traces and alerting |
| IaC | Terraform/OpenTofu with pinned providers, reviewed plans, remote state encrypted with KMS and locked. No console-click changes |
| Identity | Real OIDC with MFA; break-glass admin access is audited |
| Data | **Synthetic only.** Copying production data into staging is prohibited (masked copies need a separate privacy ADR) |
| External providers | Sandbox accounts only (email/calendar sandboxes, mock telephony) |
| Purpose of backups | Rehearse PITR and isolated restore drills before any real data exists |

### 2.4 pilot

| Aspect | Rule |
|---|---|
| Account | Production-grade AWS account built from the **same modules** as production; may be the production account with a single pilot tenant, decided by ADR at S10/S11 |
| Data | Real data of the one contracted pilot customer, limited to the signed scope (users, recipients, channels) |
| Effects | Real external actions only via the policy/tool gateway with named approvers; pause/stop drills (WF-10) passed |
| Access | Least-privilege IAM, no standing human DB access, audited break-glass, on-call owner named |
| Prerequisites | H5 outreach activation record, H6 staging readiness certificate, legal and contact-policy sign-off |

### 2.5 production

| Aspect | Rule |
|---|---|
| Topology | Blueprint §13.1: CloudFront/WAF/TLS → ALB → ECS Fargate API (2+ AZs) → RDS PostgreSQL Multi-AZ with PITR; private S3 with KMS; Secrets Manager and IAM workload identity; Temporal Cloud or reviewed self-hosted; independent ECS workers → policy/tool gateway → restricted egress; OTel throughout |
| Isolation | Separate logical schemas for app and Temporal persistence (if self-hosted); RLS as defence in depth (ADR-010); silo option per contract |
| Change control | Signed images, SBOM per release, expand-contract migrations, canary deployment, feature flags, rollbackable images, Temporal workflow versioning review |
| Access | No human write access to the DB outside audited break-glass; CI deploys via OIDC; separate control-plane and data-plane identities (TB-08) |

---

## 3. Access matrix

| Capability | local | CI | staging | pilot | production |
|---|---|---|---|---|---|
| Synthetic data | yes | yes | yes | test tenants only | test tenants only |
| Real customer data | **no** | **no** | **no** | signed pilot scope only | contract scope |
| Real outbound email/calendar/voice | **no** | **no** | **no** (sandbox) | restricted, approved | within policy |
| Paid model API | **no** (mock) | **no** | budgeted, synthetic prompts only, after OPEN-05 | after OPEN-05 + DPA | after OPEN-05 + DPA |
| AWS credentials | **none** | none until S10, then OIDC deploy role for staging only | OIDC/workload identity | workload identity | workload identity |
| Human DB shell | yes (local) | n/a | audited, read-only by default | break-glass only | break-glass only |
| Who may deploy | developer | CI on PR | CI from `main` after review | CI + H7 approver | CI + H8 signatories |

---

## 4. Region and data residency

| Item | Status |
|---|---|
| Primary AWS region for staging | **OWNER DECISION REQUIRED** (OPEN-03; default while unresolved: local only) |
| Primary AWS region for pilot/production | **OWNER DECISION REQUIRED** (OPEN-03, depends on the first customer, decided by customer and security at S09) |
| Data residency guarantees offered to customers | **OWNER DECISION REQUIRED.** None may be claimed until contracted and evidenced (§11.6) |
| Cross-border processing (including model providers and subprocessors) | **OWNER DECISION REQUIRED.** Disabled pending jurisdiction pack (OPEN-10). India DPDP Rules apply if Indian personal data is processed (blueprint ref. 14) |
| Backup/DR copy region (cross-region vs same-region) | **OWNER DECISION REQUIRED.** Must respect the residency decision |
| Temporal Cloud region availability | Verify against the chosen region in the OPEN-04 ADR at S10 |

Per blueprint §9.1 the `tenants.region` column records each tenant's region, so routing and residency can be
enforced per tenant once these decisions are made.

---

## 5. Backup, PITR and recovery targets (proposals)

All values are **PROPOSED**. They become commitments only after an isolated restore drill measures them (§13.5)
and a human signs H6/H8.

| Profile | Database backup | Proposed RPO | Proposed RTO | Object storage | Verification |
|---|---|---|---|---|---|
| local | none (volume persistence only) | n/a | n/a | local volume | restart-persistence test (ROS-008) |
| CI | none | n/a | n/a | none | n/a |
| staging | RDS automated backups + PITR, retention 7 days (proposal) | ≤ 24 h | ≤ 8 h | S3 versioning | **restore drill to an isolated environment at S10** (H6) |
| pilot | RDS PITR, retention 14–35 days (proposal) + encrypted snapshot copy per residency decision | **≤ 15 min** | **≤ 4 h** | S3 versioning + lifecycle, KMS | quarterly restore drill + provider reconciliation rehearsal |
| production | RDS Multi-AZ + PITR, retention 35 days (proposal) + periodic encrypted snapshots per residency decision | **≤ 15 min** (first enterprise tier, §13.3) | **≤ 4 h** (first enterprise tier, §13.3) | S3 versioning, lifecycle, KMS (Object Lock to be decided for audit exports) | scheduled isolated restore drill; evidence in `docs/evidence/` |

Recovery rules carried from §13.5:

* Multi-AZ is availability, not backup.
* Configuration and policy versions are part of recovery.
* **Reconcile external providers before replaying any outbound action after a restore.**
* Temporal history recovery follows the OPEN-04 decision. Workers must not rely on local disk.

---

## 6. Proposed `make` target contract (blueprint §15.4)

These targets are an **implementation contract**. None exists yet. The root `Makefile` is owned by
ROS-001, and S00 does not create it. Each target must be created, validated and evidenced in the sprint listed.

| Target | Contract | Implementing sprint / ticket | Notes |
|---|---|---|---|
| `make bootstrap` | Install pinned Python (uv) and JS (pnpm) dependencies from lockfiles | S01 / ROS-001 (JS part S06) | No `-U` upgrades |
| `make up` | Start local stack: PostgreSQL. Temporal added via `workflow` profile from S03. `STACK=gate`: dedicated ephemeral gate/CI DB (tmpfs, connection logging) | S01 / ROS-001 (wraps `infra/local/docker-compose.yml` [+ `docker-compose.gate.yml`]) | Waits for `healthy` |
| `make migrate` | Apply Alembic migrations as `revenueos_owner` | S01 / ROS-004 | Never as superuser |
| `make seed` | Synthetic tenants, test principal, mock provider fixtures | S01 / ROS-003 (fixtures grow S05–S08) | Synthetic only |
| `make api` | Run FastAPI locally | S01 / ROS-005–006 | Connects as `revenueos_app` |
| `make web` | Run Vue dev server | S06 | |
| `make worker` | Run local workers | S02 (outbox relay) / S03 (Temporal worker) | Needs `workflow` profile from S03 |
| `make demo` | Deterministic demonstration | S01 / ROS-009 (goal intake); vertical slice at S08 | |
| `make test` | Unit and integration tests against local PostgreSQL | S01 / ROS-008 | Uses `revenueos_test` DB |
| `make inspector` | Provision the D-06 inspector (Q-61 (ADR-Q2) operator step, Unix socket) | S01 / ROS-001 | Local/test only, after the last migration |
| `make gate-a07` | A-07 gate: blank ephemeral DB → migrate → seed → inspector → API → S01-SEC-01…08 → superuser-use audit | S01 / ROS-001 | Exit 0 PASS, 3 not e2e-complete, 1 FAIL |
| `make scan` | Pin check (digests, action SHAs, no `down -v`), gitleaks (working tree incl. `docs/**` + history), pip-audit + self-tests | S01 / ROS-001, ROS-009 | Allowlist: synthetic key (path + fingerprint) and `example-*` only |
| `make test-security` | Negative auth, cross-tenant, abuse tests | S01 (tenant denial, ROS-003/006/008); hardened S09 | |
| `make test-e2e` | Playwright web and mobile viewport cases | S06 | |
| `make lint` | Ruff, TS lint, formatting | S01 / ROS-001, ROS-009 (TS at S06) | |
| `make typecheck` | mypy, TypeScript check | S01 / ROS-009 (TS at S06) | |
| `make eval` | Agent evaluations | S04 (harness) / S05 (thresholds) | After agent runtime exists |
| `make sbom` | Software bill of materials | Recommended S01 (ROS-009 dependency scans); **mandatory by S10** | Per release |
| `make down` | Stop local stack **without** deleting volumes | S01 / ROS-001 | Must never pass `-v` |
| `make reset-*` | **Not provided.** If ever added: local-only env guard, loopback DSN check, explicit volume names, typed confirmation, refuses in CI/cloud | — | Blueprint §15.4 prohibition |

Cloud-facing targets (`plan-staging`, `deploy-staging`, `restore-drill`, …) are **out of scope until S10** and
must run only from CI with OIDC, never from a developer workstation with long-lived keys.

---

## 7. Open questions and ADR candidates

| ID | Question | Default until decided | Decider / when |
|---|---|---|---|
| OPEN-03 | Hosting region(s) and residency | Local only | Owner + customer + security, S09 |
| OPEN-04 | Temporal Cloud vs self-hosted | Local dev server only | SRE + security, S10 |
| Q-41 (ADR-PLAT-01) (proposed) | PostgreSQL major for production (17 locally now; confirm the RDS-supported minor at S10) | 17.12 locally | SRE, S10 |
| Q-42 (ADR-PLAT-02) (proposed) | Local S3 emulator (MinIO licensing and distribution vs alternative vs none) | `storage` profile unused | Platform + legal, before first object-storage ticket |
| Q-43 (ADR-PLAT-03) (proposed) | Pilot in a separate account vs the production account with an isolated tenant | Separate account | SRE + security, S10/S11 |
| Q-44 (ADR-PLAT-04) (proposed) | Automated image/action update bot | Digests and action SHAs pinned in ROS-001 (manual updates: tag and digest together) | Platform, S01 |
