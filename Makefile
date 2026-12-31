# Revenue OS — command contract (blueprint §15.4; ROS-001, plus the CI parts of ROS-009).
# Owner: Platform agent. Local and CI profiles only: nothing here deploys, provisions cloud
# resources, sends messages or uses real data. `make help` lists the targets.
#
# Variables
#   STACK=local|gate   local = developer stack (project revenueos-local, port 55432, volume revenueos_local_pgdata)
#                      gate  = dedicated gate/CI DB (project revenueos-gate, port 25433, tmpfs data,
#                              connection logging on). CI uses STACK=gate.
#   DB=dev|test        database for migrate / seed / api (revenueos | revenueos_test). Test suites always use test.
#   PROFILE=workflow   `make up` only: start Temporal too, without its web UI. PROFILE=workflow-ui: with the UI on
#                      127.0.0.1:58233 (SR-118); not both at once
#   SUITES='…'         `make test` only: which suites, default all: contracts persistence api workers orchestrator
#                      usage policy agents qa. The hosted jobs run them in four parts beside each other (ci.yml,
#                      job db-tests-part)
#   GATE=1             gate mode for test / test-security: REVENUEOS_REQUIRE_IMPLEMENTATION=1, so a missing
#                      implementation is a hard error, never a skip.
#   GITLEAKS=path      gitleaks binary (default: .tools/bin/gitleaks from `make tools`, else PATH)
#   KEEP=1             `make demo` only: leave the gate PostgreSQL running afterwards (stop it with `make gate-down`)
#
# Database URLs: exactly five, named by role. Three from S01-ratified §8.2: REVENUEOS_APP_DATABASE_URL,
# REVENUEOS_MIGRATION_DATABASE_URL, REVENUEOS_INSPECTOR_DATABASE_URL. Two from S02-ratified §5 (D-27):
# REVENUEOS_RELAY_DATABASE_URL, REVENUEOS_PURGE_DATABASE_URL. infra/local/run-with-env.sh derives
# them from infra/local/.env and hands each command ONLY the ones it needs (--dsns). The superuser
# credentials are read by `docker compose` alone (A-13).
#
# Every target checks its prerequisites first and stops with exit 2 and a one-line reason.
# There is deliberately NO reset/clean target, and `down` never removes volumes (blueprint §15.4).

SHELL := bash
.SHELLFLAGS := -euo pipefail -c
.ONESHELL:
.DEFAULT_GOAL := help
MAKEFLAGS += --no-builtin-rules

STACK ?= local
DB ?= dev
GATE ?= 0
PROFILE ?=
ALL_SUITES := contracts persistence api workers orchestrator usage policy agents qa
SUITES ?= $(ALL_SUITES)

UV_VERSION := 0.11.32
PYTHON_VERSION := 3.13
TOOLS_BIN := .tools/bin
GITLEAKS ?= $(if $(wildcard $(TOOLS_BIN)/gitleaks),$(TOOLS_BIN)/gitleaks,gitleaks)

RUN := infra/local/run-with-env.sh --stack $(STACK)
VENV := .venv/bin
BUILD := build
ART := $(BUILD)/test
GATE_FLAG := $(if $(filter 1,$(GATE)),REVENUEOS_REQUIRE_IMPLEMENTATION=1,)
, := ,
TYPECHECK_SRC := packages/contracts/src packages/persistence/src packages/usage/src packages/policy/src packages/agents/src \
                 packages/orchestrator/src $(wildcard apps/api/src apps/workers/src)
# SR-12 operator windows for `make audit-superuser`, written by `make inspector`. SR-22(b): the file is
# bound to ONE postgres container (the one whose log the audit reads): line 1 is `# container <id>`,
# and it starts fresh whenever `make up` / `make inspector` find a different container, so it never
# grows across stack runs. The audit ignores a file recorded for another container (fail closed).
OPWIN := $(ART)/operator-windows-$(STACK).txt

# ---- prerequisite checks (each fails loudly with exit 2) ------------------------------------------
define need_uv
	command -v uv >/dev/null || { echo "make: prerequisite missing: uv $(UV_VERSION) (https://docs.astral.sh/uv/)" >&2; exit 2; }
	uv --version | grep -q "^uv $(UV_VERSION)\b" || { echo "make: uv $(UV_VERSION) required, found '$$(uv --version)'" >&2; exit 2; }
endef
define need_docker
	command -v docker >/dev/null || { echo "make: prerequisite missing: docker (Engine + Compose v2)" >&2; exit 2; }
	docker compose version >/dev/null || { echo "make: prerequisite missing: docker compose v2 plugin" >&2; exit 2; }
endef
define need_envfile
	test -f infra/local/.env || { echo "make: missing infra/local/.env; run: cp infra/local/.env.example infra/local/.env" >&2; exit 2; }
endef
define need_venv
	test -x $(VENV)/python || { echo "make: root .venv missing; run 'make bootstrap'" >&2; exit 2; }
endef
define need_testvenv
	test -x tests/.venv/bin/pytest || { echo "make: tests/.venv missing; run 'make bootstrap'" >&2; exit 2; }
endef
define need_postgres
	$(RUN) compose ps --status running --services 2>/dev/null | grep -qx postgres \
	  || { echo "make: PostgreSQL ($(STACK) stack) is not running; run 'make up STACK=$(STACK)'" >&2; exit 2; }
endef
define opwin_bind
	opwin_cid="$$($(RUN) compose ps -q postgres)"
	[[ "$$opwin_cid" =~ ^[0-9a-f]{12,64}$$ ]] || { echo "make: cannot identify the $(STACK) postgres container" >&2; exit 2; }
	mkdir -p $(ART)
	if [[ "$$(head -n 1 $(OPWIN) 2>/dev/null || true)" != "# container $$opwin_cid" ]]; then
	  printf '# container %s\n' "$$opwin_cid" > $(OPWIN)
	  echo "operator windows: $(OPWIN) started fresh for container $${opwin_cid:0:12} (SR-22)"
	fi
endef
# The running Temporal server of the stack, with or without its UI -> temporal_address=127.0.0.1:<port>.
define find_temporal
	temporal_address="$$($(RUN) compose port temporal 7233 2>/dev/null || $(RUN) compose port temporal-ui 7233 2>/dev/null || true)"
	[[ "$$temporal_address" =~ ^127\.0\.0\.1:[1-9][0-9]*$$ ]] \
	  || { echo "make: Temporal ($(STACK) stack) is not running; run 'make up STACK=$(STACK) PROFILE=workflow'" >&2; exit 2; }
endef
# The local stack of another copy of this repository is not changed (SR-150). Before the first `compose exec` and the first file.
define own_folder
	$(if $(filter gate,$(STACK)),,$(RUN) check-folder)
endef
# An operator step with its SR-12 window from the container's clock; run opwin_bind first.
# Arguments: window label, script (s02-operator: D-26, D-37; s03-operator: D-53; s04-operator: D-61), its step, database (dev|test).
define operator
	op_from="$$($(RUN) compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ)"
	op_rc=0
	$(RUN) --db $(4) --dsns $(2) infra/local/$(2).sh $(3) || op_rc=$$?
	echo "$(1) $$op_from $$($(RUN) compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" >> $(OPWIN)
	if [[ $$op_rc != 0 ]]; then exit $$op_rc; fi
endef
# Migration 0004 needs the role revenueos_monitor, migration 0005 the role revenueos_agent. Only the disposable gate stack gets
# them from here. On the local stack a person creates them, each after the owner's approval of its stage (S03- and S04-ratified
# section 2); until then nothing there is changed.
define stage_roles_there
	role_rc=0
	$(RUN) --db $(1) --dsns app $(VENV)/python -I -c 'import os, sys, psycopg
	db = psycopg.connect(os.environ["REVENUEOS_APP_DATABASE_URL"], connect_timeout=10)
	found = {name for name, in db.execute("SELECT rolname FROM pg_roles")}
	lacks = ("revenueos_monitor" not in found) + 2 * ("revenueos_agent" not in found)
	sys.exit(3 + lacks if lacks else 0)' || role_rc=$$?
	missing=()
	case $$role_rc in
	  0) ;;
	  4) missing=("0004 revenueos_monitor S03 s03-operator") ;;
	  5) missing=("0005 revenueos_agent S04 s04-operator") ;;
	  6) missing=("0004 revenueos_monitor S03 s03-operator" "0005 revenueos_agent S04 s04-operator") ;;
	  *) echo "make: STOPPED, nothing was changed: the database did not say whether the roles revenueos_monitor and revenueos_agent exist" >&2
	     exit 2 ;;
	esac
	if (($${#missing[@]})); then
	  echo "make: STOPPED, nothing was changed. This database does not have every role that the migrations need." >&2
	  echo "  This is your own local stack, so make never creates a role by itself." >&2
	  for one in "$${missing[@]}"; do
	    read -r migration role stage step <<<"$$one"
	    echo "  Migration $$migration needs the role $$role. It may be created once the owner has approved the pull request" >&2
	    echo "  that carries docs/decisions/$$stage-ratified.md section 2. After that, run this once (it refuses, and says how" >&2
	    echo "  to go on, as long as the owner has not confirmed the approval):" >&2
	    echo "    infra/local/run-with-env.sh --stack local --dsns $$step infra/local/$$step.sh before-migration" >&2
	  done
	  echo "  Then run this make command again." >&2
	  exit 2
	fi
endef
# Only the app and the owner role may take advisory locks (SR-153). The database may be older than this code: then stop with one
# clear line, not half way. The gate stack gets these rights with the S04 operator step. Arguments: database (dev|test), who asks.
define lock_rights_there
	$(RUN) --db $(1) --dsns app $(VENV)/python -I -c 'import sys
	from revenueos_persistence.role_catalog import main
	sys.exit(main(["lock-rights"]))' \
	  || { echo "$(2): STOPPED, nothing was changed or started; the line above says why" >&2; exit 2; }
endef
# All that a migration needs before it runs, and what follows it. Argument: database (dev|test).
define before_migration
	$(if $(filter gate,$(STACK)),,$(call stage_roles_there,$(1)))
	$(if $(filter gate,$(STACK)),,$(call lock_rights_there,$(1),make))
	$(call operator,s02-step-a,s02-operator,before-migration,$(1))
	$(if $(filter gate,$(STACK)),$(call operator,s03-before,s03-operator,before-migration,$(1)))
	$(if $(filter gate,$(STACK)),$(call operator,s04-before,s04-operator,before-migration,$(1)))
endef
define after_migration
	$(call operator,s02-step-b,s02-operator,after-migration,$(1))
	$(if $(filter gate,$(STACK)),$(call operator,s03-after,s03-operator,after-migration,$(1)))
	$(if $(filter gate,$(STACK)),$(call operator,s04-after,s04-operator,after-migration,$(1)))
endef

.PHONY: help bootstrap tools up down migrate check-events relay-once purge-keys seed inspector api test test-security gate-a07 gate-s01 gate-fi gate-fi-base gate-fi-s03 gate-fi-s04 gate-down demo demo-s02 demo-s03 demo-s04 \
        worker temporal-check lint typecheck sbom scan scan-source scan-one-writer scan-pins scan-secrets scan-deps audit-superuser rotate-local-passwords upgrade-status upgrade-local put-back \
        test-rotation

help: ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-16s %s\n", $$1, $$2}'

bootstrap: ## Install pinned deps from uv.lock (root .venv) and the QA venv (tests/.venv); never upgrades
	$(need_uv)
	uv sync --locked --all-packages --all-extras \
	  || { echo "make: uv sync failed. If uv reports 'Workspace members must be declared as workspace sources', a member (apps/api) still uses a path source; it must use { workspace = true } (see pyproject.toml)." >&2; exit 1; }
	uv venv --allow-existing --python $(PYTHON_VERSION) tests/.venv
	mkdir -p $(BUILD)
	# QA venv: tests/requirements-test.txt pins, constrained to the versions in uv.lock so both agree.
	uv export --frozen --all-packages --all-extras --no-emit-workspace --no-hashes --format requirements.txt \
	  -o $(BUILD)/lock-constraints.txt >/dev/null
	uv pip install --python tests/.venv/bin/python -c $(BUILD)/lock-constraints.txt -r tests/requirements-test.txt
	# All workspace packages: contracts for the schema tests, and api (with persistence, which it needs)
	# for tests/security/unit, which imports revenueos_api and is a hard error in gate mode without it.
	uv pip install --python tests/.venv/bin/python -c $(BUILD)/lock-constraints.txt \
	  -e packages/contracts -e packages/persistence -e packages/usage -e packages/policy -e packages/agents \
	  -e packages/orchestrator -e apps/api -e apps/workers
	echo "bootstrap: Python done. JS (pnpm) dependencies: not applicable until S06."

tools: ## Download pinned, SHA-256-verified gitleaks and actionlint into .tools/bin
	.github/scripts/install_tool.sh gitleaks $(TOOLS_BIN)
	.github/scripts/install_tool.sh actionlint $(TOOLS_BIN)

up: ## Start PostgreSQL (STACK=local|gate), with PROFILE=workflow Temporal too, and wait until healthy
	$(need_docker)
	$(need_envfile)
	case "$(PROFILE)" in
	  "") services=(postgres) ;;
	  workflow) services=(postgres temporal) ;;
	  workflow-ui) test "$(STACK)" = local || { echo "make: the Temporal UI runs in the local stack only" >&2; exit 2; }
	    services=(postgres temporal-ui) ;;
	  *) echo "make: PROFILE must be workflow or workflow-ui" >&2; exit 2 ;;
	esac
	$(RUN) compose up -d --wait --wait-timeout 180 "$${services[@]}"
	$(RUN) compose ps
	$(opwin_bind)

down: ## Stop the stack; named volumes (your data) are KEPT (the gate stack's tmpfs data is discarded)
	$(need_docker)
	$(need_envfile)
	$(RUN) compose --profile workflow --profile workflow-ui down

migrate: ## Operator steps before, migrations as the owner role (DB=dev|test; migration URL only), operator steps after
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	$(opwin_bind)
	$(call before_migration,$(DB))
	$(RUN) --db $(DB) --dsns migration $(VENV)/revenueos-migrate upgrade head
	$(RUN) --db $(DB) --dsns migration $(VENV)/revenueos-migrate current
	$(call after_migration,$(DB))

check-events: ## SR-85: list quarantined, long-waiting and receipt-less events of every tenant (DB=dev|test); exit 3 if any
	$(need_envfile)
	$(need_docker)
	$(need_postgres)
	$(opwin_bind)
	$(call operator,s02-check-events,s02-operator,check-events,$(DB))

seed: ## Create/converge the synthetic tenants as the owner (DB=dev|test); ids -> infra/local/.state/
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	mkdir -p infra/local/.state && chmod 700 infra/local/.state
	$(RUN) --db $(DB) --dsns migration $(VENV)/revenueos-seed --env-file infra/local/.state/seed-$(STACK)-$(DB).env
	echo "seed: ids written to infra/local/.state/seed-$(STACK)-$(DB).env"

inspector: ## Provision the D-06 read-only inspector on revenueos_test (Q-61 (ADR-Q2); after the LAST migration)
	$(need_envfile)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	test -x tests/fixtures/create_inspector_role.sh || { echo "make: tests/fixtures/create_inspector_role.sh missing" >&2; exit 2; }
	# SR-12: record the operator window from the container's clock for `make audit-superuser`, in the
	# file bound to this container (SR-22: fresh per container, never accumulated across stack runs).
	$(opwin_bind)
	t0="$$($(RUN) compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ)"
	$(RUN) --db test --dsns inspector tests/fixtures/create_inspector_role.sh
	echo "inspector $$t0 $$($(RUN) compose exec -T postgres date -u +%Y-%m-%dT%H:%M:%S.%3NZ)" >> $(OPWIN)

api: ## Run the API (`revenueos-api` console script) as the app role against DB=dev|test; app URL only
	$(need_envfile)
	$(need_venv)
	test -f apps/api/pyproject.toml || { echo "make: BLOCKED: apps/api does not exist yet" >&2; exit 2; }
	test -x $(VENV)/revenueos-api || { echo "make: revenueos-api not installed; run 'make bootstrap'" >&2; exit 2; }
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	$(RUN) --db $(DB) --dsns app $(VENV)/revenueos-api

relay-once: ## Deliver all waiting events once and stop (DB=dev|test); relay and app URLs and the stack's Temporal only
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	$(find_temporal)
	$(RUN) --db $(DB) --profile $(if $(filter test,$(DB)),test,local) --dsns relay,app \
	  env REVENUEOS_TEMPORAL_ADDRESS="$$temporal_address" $(VENV)/revenueos-relay --once

purge-keys: ## Delete expired idempotency keys (DB=dev|test); purge URL only
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	$(RUN) --db $(DB) --profile $(if $(filter test,$(DB)),test,local) --dsns purge $(VENV)/revenueos-purge

worker: ## Run relay, the three Temporal workers and monitor (DB=dev|test) until Ctrl-C; each gets only its own database URL
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	$(find_temporal)
	# Until the owner has approved S04 there is no role for the agent worker, and without that program every goal would wait for ever
	# at its first question to the model. So ask first: all five programs start, or none.
	$(RUN) --db $(DB) --dsns agent env PGCONNECT_TIMEOUT=10 $(VENV)/python -I -c \
	  'import os, psycopg; psycopg.connect(os.environ["REVENUEOS_AGENT_DATABASE_URL"]).close()' 2>/dev/null \
	  || { echo "make worker: STOPPED, nothing was started: the database login revenueos_agent does not work yet (the role, or REVENUEOS_AGENT_PASSWORD in infra/local/.env, is missing); what to do: docs/runbooks/S04_LOCAL_UPGRADE.md" >&2; exit 2; }
	$(call lock_rights_there,$(DB),make worker)
	pids=()
	stopping=0
	# Started in the background, they do not see Ctrl-C; they are told here. If make itself is killed, the kernel tells them.
	start() {
	  setpriv --pdeathsig TERM $(RUN) --db $(DB) --profile $(if $(filter test,$(DB)),test,local) --dsns "$$1" \
	    env REVENUEOS_TEMPORAL_ADDRESS="$$temporal_address" "$(VENV)/$$2" &
	  pids+=("$$!")
	}
	stop_all() {
	  stopping=1
	  kill -TERM "$${pids[@]}" 2>/dev/null || true
	}
	trap stop_all INT TERM HUP
	start relay,app revenueos-relay
	start none revenueos-workflow-worker
	start app revenueos-activity-worker
	start agent revenueos-agent-worker
	start monitor revenueos-monitor
	# One that ends by itself is a fault: stop the others and say so. They are only useful together.
	rc=0
	wait -n "$${pids[@]}" || rc=$$?
	asked=$$stopping
	stop_all
	for _ in $$(seq 1 250); do
	  alive=0
	  for pid in "$${pids[@]}"; do if kill -0 "$$pid" 2>/dev/null; then alive=1; fi; done
	  if [[ $$alive = 0 ]]; then break; fi
	  sleep 0.1
	done
	kill -KILL "$${pids[@]}" 2>/dev/null || true
	wait || true
	if [[ $$asked = 1 ]]; then echo "make worker: stopped"; exit 0; fi
	echo "make worker: FAILED: a process ended by itself (exit $$rc; its last line above says why); all are stopped" >&2
	exit 1

test: ## Unit + integration: contracts, persistence (DB + throwaway role DB), apps/*, orchestrator, usage, policy, agents, QA suite (GATE=1: gate mode; SUITES='…': only these)
	suites=" $(strip $(SUITES)) "
	wanted() { [[ "$$suites" == *" $$1 "* ]]; }
	[[ "$$suites" =~ [a-z] ]] || { echo "make: SUITES names no suite; known: $(ALL_SUITES)" >&2; exit 2; }
	for suite in $$suites; do
	  case " $(ALL_SUITES) " in *" $$suite "*) ;; *) echo "make: unknown suite '$$suite' in SUITES; known: $(ALL_SUITES)" >&2; exit 2 ;; esac
	done
	$(need_envfile)
	$(need_venv)
	$(need_testvenv)
	$(need_docker)
	$(own_folder)
	$(need_postgres)
	# The persistence suite migrates the test DB. Without it the API's database tests need one that is already migrated.
	if [[ $(STACK) = gate ]] && wanted api && ! wanted persistence; then
	  at="$$($(RUN) --db test --profile test --dsns migration $(VENV)/revenueos-migrate current 2>/dev/null)" || at=""
	  [[ "$$at" == *"(head)"* ]] || { echo "make test: STOPPED, nothing was run: the test database of the gate stack is not at the newest migration. First run 'make migrate STACK=gate DB=test', or add persistence to SUITES" >&2; exit 2; }
	fi
	mkdir -p $(ART)
	$(opwin_bind)
	# The migrations need the relay, purge, monitor and agent roles before they run; the persistence suite migrates the test DB.
	if wanted persistence || wanted api; then
	$(call before_migration,test)
	fi
	# Every suite runs even if an earlier one fails; the target fails if ANY suite failed.
	rm -f $(ART)/{contracts,persistence,api,workers,orchestrator,usage,policy,agents,s01}-junit.xml  # so that a suite that did not run leaves no file of an earlier run
	failed=()
	if wanted contracts; then
	  echo "== test: packages/contracts"
	  $(VENV)/pytest -c packages/contracts/pyproject.toml packages/contracts/tests -q -p no:cacheprovider --junitxml=$(ART)/contracts-junit.xml || failed+=(contracts)
	fi
	if wanted persistence; then
	echo "== test: packages/persistence (revenueos_test on the $(STACK) stack; downgrades/upgrades it)"
	$(RUN) --db test --profile test --dsns app,migration \
	  $(VENV)/pytest -c packages/persistence/pyproject.toml packages/persistence/tests -q -p no:cacheprovider --junitxml=$(ART)/persistence-junit.xml \
	  || failed+=(persistence)
	# The suite downgrades and upgrades, which takes the purge grant away (SR-77): give it again (step B).
	$(call after_migration,test)
	fi
	if ! wanted api; then :
	elif compgen -G 'apps/api/tests/test_*.py' >/dev/null; then
	  # The API's database tests leave audit rows, which make a later 0003 downgrade refuse. So they get
	  # the owner URL only on the disposable gate stack (CI); on the local stack they skip and say why.
	  echo "== test: apps/api $(if $(filter gate,$(STACK)),(with database tests),(database tests skipped: STACK=gate runs them))"
	  $(RUN) --db test --profile test --dsns $(if $(filter gate,$(STACK)),app$(,)migration,app) $(VENV)/pytest -c apps/api/pyproject.toml apps/api/tests -q -p no:cacheprovider --junitxml=$(ART)/api-junit.xml \
	    || failed+=(api)
	else
	  echo "== test: apps/api: no tests present (apps/api/tests/test_*.py) - nothing run"
	fi
	# The workers' tests start their own throwaway PostgreSQL, so they get no URL of this stack.
	if wanted workers; then
	  echo "== test: apps/workers"
	  $(RUN) --profile test --dsns none $(VENV)/pytest -c apps/workers/pyproject.toml apps/workers/tests -q -p no:cacheprovider --junitxml=$(ART)/workers-junit.xml \
	    || failed+=(workers)
	fi
	if ! wanted orchestrator; then :
	elif compgen -G 'packages/orchestrator/tests/test_*.py' >/dev/null; then
	  echo "== test: packages/orchestrator"
	  $(RUN) --profile test --dsns none $(VENV)/pytest -c packages/orchestrator/pyproject.toml packages/orchestrator/tests -q -p no:cacheprovider --junitxml=$(ART)/orchestrator-junit.xml \
	    || failed+=(orchestrator)
	else
	  echo "== test: packages/orchestrator: no tests present (packages/orchestrator/tests/test_*.py) - nothing run"
	fi
	# S04. Like the workers' and the orchestrator's: a test that needs PostgreSQL starts a throwaway one. No test at all is red.
	for suite in usage policy agents; do
	  if wanted $$suite; then
	    echo "== test: packages/$$suite"
	    $(RUN) --profile test --dsns none $(VENV)/pytest -c packages/$$suite/pyproject.toml packages/$$suite/tests -q -p no:cacheprovider --junitxml=$(ART)/$$suite-junit.xml \
	      || failed+=($$suite)
	  fi
	done
	# QA suite. Dev mode: no DB URLs, so the DB-level rows skip with their documented reason (the
	# persistence suite above re-creates the tables, which drops the inspector's grants; the A-07 rows
	# run in `make gate-a07`). GATE=1: app + inspector URLs, every missing precondition is an error.
	if wanted qa; then
	echo "== test: QA suite tests/ $(if $(GATE_FLAG),(GATE MODE),(dev mode: unavailable implementation is skipped))"
	$(RUN) --db test --profile test --dsns $(if $(GATE_FLAG),app$(,)inspector$(,)relay$(,)purge,none) env $(GATE_FLAG) \
	  tests/.venv/bin/pytest tests -v -rA -p no:cacheprovider --junitxml=$(ART)/s01-junit.xml 2>&1 \
	  | tee $(ART)/s01-pytest.log || failed+=(qa)
	fi
	# Only persistence and api use the gate stack. Without them, one connection as the app role shows that its log, which
	# `make audit-superuser` reads, was really on until the end; the audit refuses a log without one.
	if [[ $(STACK) = gate ]] && ! wanted persistence && ! wanted api; then
	  $(RUN) --db test --profile test --dsns app $(VENV)/python -I -c 'import os, psycopg; psycopg.connect(os.environ["REVENUEOS_APP_DATABASE_URL"], connect_timeout=10).close()' \
	    || failed+=(app-role-connection)
	fi
	if (( $${#failed[@]} )); then echo "make test: FAILED suites: $${failed[*]}" >&2; exit 1; fi
	if [[ "$$suites" == " $(ALL_SUITES) " ]]; then echo "make test: all suites passed"; else echo "make test: passed:$$suites"; fi

test-security: ## Security + CI rows (tests/security, tests/ci) from the S01 security test list (GATE=1: gate mode)
	$(need_envfile)
	$(need_testvenv)
	$(own_folder)
	mkdir -p $(ART)
	$(RUN) --db test --profile test --dsns app,inspector,relay,purge env $(GATE_FLAG) \
	  tests/.venv/bin/pytest tests/security tests/ci -rA -p no:cacheprovider --junitxml=$(ART)/security-junit.xml 2>&1 \
	  | tee $(ART)/security-pytest.log

gate-a07: ## A-07 GATE on a fresh ephemeral DB: migrate from blank -> seed -> inspector -> (API) -> rows -> audit
	$(need_envfile)
	$(need_docker)
	$(need_venv)
	$(need_testvenv)
	infra/local/gate-a07.sh

gate-s01: ## S01 gate G1-G3 on the GATE stack (blank tmpfs DB): migrate, seed, inspector, API, full QA suite in gate mode, audit; EXCLUDED == gate_exclusions.toml
	$(need_envfile)
	$(need_docker)
	$(need_venv)
	$(need_testvenv)
	test -x infra/local/gate-s01.sh || { echo "make: infra/local/gate-s01.sh missing or not executable" >&2; exit 2; }
	infra/local/gate-s01.sh

gate-fi: ## S01 gate G4, the S03 kill tests and the S04 crash tests: the three parts below, beside each other
	$(need_docker)
	$(need_venv)
	$(need_testvenv)
	infra/local/gate-fi.sh all

gate-fi-base: ## Failure injection 5/5 + Q-100 (SRQ-3) + S02 on a THROWAWAY stack (fi_stack.sh up/run/down; always torn down)
	$(need_docker)
	$(need_venv)
	$(need_testvenv)
	infra/local/gate-fi.sh base

gate-fi-s03: ## S03 gate: kill tests W1-W12, outages and monitor on a THROWAWAY stack of its own (always torn down)
	$(need_docker)
	$(need_venv)
	$(need_testvenv)
	infra/local/gate-fi.sh s03

gate-fi-s04: ## S04 gate: crash and race tests of the model call on a THROWAWAY stack of its own (always torn down)
	$(need_docker)
	$(need_venv)
	$(need_testvenv)
	infra/local/gate-fi.sh s04

demo: ## S01 demo (ROS-009) on the GATE stack (blank tmpfs DB, synthetic tenants): 202, replay, 409, tenant isolation, API restart, PostgreSQL rows; expected vs actual; always torn down (KEEP=1: DB left up)
	@# quiet recipe (.ONESHELL: the prefix covers every line), so the demo output starts at its own first line
	$(need_envfile)
	$(need_docker)
	$(need_venv)
	test -x infra/local/demo-s01.sh || { echo "make: infra/local/demo-s01.sh missing or not executable" >&2; exit 2; }
	infra/local/demo-s01.sh

demo-s02: ## S02 demo on its own THROWAWAY stack (blank in-memory DB, synthetic tenants): commands, events, audit records, relay; always torn down
	@# quiet recipe (.ONESHELL: the prefix covers every line), as for demo
	$(need_docker)
	$(need_venv)
	test -x infra/local/demo-s02.sh || { echo "make: infra/local/demo-s02.sh missing or not executable" >&2; exit 2; }
	infra/local/demo-s02.sh

demo-s03: ## S03 demo on its own THROWAWAY stack (blank in-memory DB and Temporal, synthetic tenants): goals worked on by themselves, crash, outage, pause, deadline, monitor; always torn down
	@# quiet recipe (.ONESHELL: the prefix covers every line), as for demo
	$(need_docker)
	$(need_venv)
	test -x infra/local/demo-s03.sh || { echo "make: infra/local/demo-s03.sh missing or not executable" >&2; exit 2; }
	infra/local/demo-s03.sh

demo-s04: ## S04 demo on its own THROWAWAY stack (blank in-memory DB and Temporal, synthetic tenants, mock model): plan, tool gateway, a hostile text, a money limit, costs; always torn down
	@# quiet recipe (.ONESHELL: the prefix covers every line), as for demo
	$(need_docker)
	$(need_venv)
	test -x infra/local/demo-s04.sh || { echo "make: infra/local/demo-s04.sh missing or not executable" >&2; exit 2; }
	infra/local/demo-s04.sh

upgrade-status: ## Say at which stage your own local databases are; changes nothing (docs/runbooks/S04_LOCAL_UPGRADE.md)
	@$(need_envfile)
	$(need_docker)
	$(need_venv)
	test "$(STACK)" = local || { echo "make: this is for the local stack only (STACK=local)" >&2; exit 2; }
	infra/local/upgrade-local.sh status

upgrade-local: ## Bring your own local databases to S04, from S02 or S03; needs the owner's approval (docs/runbooks/S04_LOCAL_UPGRADE.md)
	@$(need_envfile)
	$(need_docker)
	$(need_venv)
	test "$(STACK)" = local || { echo "make: this is for the local stack only (STACK=local)" >&2; exit 2; }
	infra/local/upgrade-local.sh run

put-back: ## Put a saved copy of one of your own local databases back, COPY=infra/local/.state/….dump; the present one stays (S04_LOCAL_UPGRADE.md, "Going back")
	@$(need_envfile)
	$(need_docker)
	$(need_venv)
	test -n "$(COPY)" || { echo "make: which copy? make put-back COPY=infra/local/.state/<file>. See them with: ls infra/local/.state" >&2; exit 2; }
	infra/local/run-with-env.sh --stack $(STACK) infra/local/put-back.sh "$(COPY)"

rotate-local-passwords: ## Rotate stale role passwords in infra/local/.env and the running LOCAL cluster (Q-83 (ADR 1); ALL=1: every one)
	$(need_docker)
	$(need_envfile)
	$(need_venv)
	test "$(STACK)" = local || { echo "make: rotate-local-passwords targets the local stack only (STACK=local)" >&2; exit 2; }
	$(need_postgres)
	infra/local/rotate-local-passwords.sh $(if $(filter 1,$(ALL)),--all,)

test-rotation: ## SR-22: rotation-tool test on a DISPOSABLE tmpfs project + env copy (never infra/local/.env or a shared stack)
	$(need_docker)
	$(need_venv)
	.venv/bin/python -I infra/local/rotation_selftest.py

gate-down: ## Stop the gate stack (tmpfs data is discarded; no volume is ever removed)
	$(need_docker)
	$(need_envfile)
	infra/local/run-with-env.sh --stack gate compose --profile workflow down

lint: ## Ruff (rules in pyproject.toml) over the whole repository
	$(need_venv)
	$(VENV)/ruff --version
	$(VENV)/ruff check .

typecheck: ## mypy --strict over shipped source (packages/*, apps/*)
	$(need_venv)
	$(VENV)/mypy --version
	$(VENV)/mypy $(TYPECHECK_SRC)

scan-source: ## Source rules: imports, no model SDK, spend caps, recorded histories, published and fixed ports, shared rows (REQUIRE_BASE=1: fail without origin/main)
	$(need_venv)
	$(need_docker)
	$(VENV)/python -I tests/ci/check_imports.py
	$(VENV)/python -I tests/ci/check_model_sdk.py
	$(VENV)/python -I tests/ci/check_spend_caps.py
	$(VENV)/python -I tests/ci/check_history_files.py $(if $(filter 1,$(REQUIRE_BASE)),--require-base,)
	$(VENV)/python -I tests/ci/check_compose_ports.py
	$(VENV)/python -I tests/ci/check_ports.py
	$(VENV)/python -I tests/ci/check_shared_rows.py

scan-one-writer: ## S03-SEC-19: only goal_writes.py changes goals and writes events (BEFORE_T3=1: only for commits before S03-T3)
	$(need_venv)
	$(VENV)/python -I tests/ci/check_one_writer.py $(if $(filter 1,$(BEFORE_T3)),--before-t3,)

temporal-check: ## Start the pinned Temporal image on a throwaway stack of its own, use it once, remove it (no .env needed)
	$(need_docker)
	$(need_venv)
	compose=(docker compose -p revenueos-temporal-check -f infra/local/docker-compose.yml -f infra/local/docker-compose.gate.yml \
	  --env-file infra/local/.env.example --profile workflow)
	export REVENUEOS_GATE_TEMPORAL_PORT=0
	trap '"$${compose[@]}" down --timeout 3' EXIT
	"$${compose[@]}" up -d --wait --wait-timeout 180 temporal
	address="$$("$${compose[@]}" port temporal 7233)"
	[[ "$$address" =~ ^127\.0\.0\.1:[0-9]+$$ ]] || { echo "temporal-check: FAILED: gRPC port at '$$address'" >&2; exit 1; }
	published="$$(docker port "$$("$${compose[@]}" ps -q temporal)")"
	[[ "$$published" == "7233/tcp -> $$address" ]] || { echo "temporal-check: FAILED: more is published: $$published" >&2; exit 1; }
	$(VENV)/python -I -c 'import asyncio, sys; from temporalio.client import Client
	run = asyncio.new_event_loop().run_until_complete
	client = run(asyncio.wait_for(Client.connect(sys.argv[1], identity="revenueos-monitor"), 30))
	print("temporal-check: open workflows:", run(asyncio.wait_for(client.count_workflows(), 30)).count)' "$$address"
	echo "temporal-check: OK: the pinned image runs, answers on $$address, and publishes nothing else"

sbom: ## CycloneDX 1.5 SBOM of the runtime dependency set from uv.lock -> build/sbom/
	$(need_uv)
	mkdir -p $(BUILD)/sbom
	uv export --frozen --all-packages --no-dev --preview-features sbom-export --format cyclonedx1.5 \
	  -o $(BUILD)/sbom/revenueos-runtime.cdx.json >/dev/null
	python3 -I -c "import json,sys; d=json.load(open(sys.argv[1])); assert d['bomFormat']=='CycloneDX'; \
	print(f\"sbom: {sys.argv[1]}: CycloneDX {d['specVersion']}, {len(d['components'])} components\")" \
	  $(BUILD)/sbom/revenueos-runtime.cdx.json

scan: scan-pins scan-secrets scan-deps ## All supply-chain scans: pins, secrets, dependencies (each with a self-test)

scan-pins: ## S01-SEC-75 digest/SHA pin check + no `down -v`; plus the superuser-audit tool self-test
	$(need_venv)
	echo "== scan-pins: pin-check self-test, then repository"
	python3 -I .github/scripts/check_pins.py --self-test
	python3 -I .github/scripts/check_pins.py
	echo "== scan-pins: superuser-use audit tool self-test (S01-SEC-19)"
	$(VENV)/python -I infra/local/audit_pg_connections.py --self-test

scan-secrets: ## S01-SEC-73 gitleaks 8.30.1: working tree incl. docs/** + all history (Q-83 (ADR 1) baseline by fingerprint) + self-tests
	GITLEAKS=$(GITLEAKS) .github/scripts/secret_scan.sh

scan-deps: ## S01-SEC-74 lock freshness + pip-audit (hash-pinned uv.lock; QA requirements) + self-test
	$(need_uv)
	$(need_venv)
	mkdir -p $(BUILD)/audit
	uv lock --check
	uv export --frozen --all-packages --all-extras --no-emit-workspace --format requirements.txt \
	  -o $(BUILD)/audit/requirements-locked.txt >/dev/null
	$(VENV)/pip-audit --strict --require-hashes --disable-pip -r $(BUILD)/audit/requirements-locked.txt
	# tests/requirements-test.txt has exact pins but no hashes yet (QA-owned).
	$(VENV)/pip-audit --strict --disable-pip --no-deps -r tests/requirements-test.txt
	echo "== scan: dependency-audit self-test: a known-vulnerable pin (generated now, never installed) must fail"
	printf 'jinja2==2.10\n' > $(BUILD)/audit/selftest-vulnerable.txt
	if $(VENV)/pip-audit --disable-pip --no-deps -r $(BUILD)/audit/selftest-vulnerable.txt >$(BUILD)/audit/selftest.out 2>&1; then
	  cat $(BUILD)/audit/selftest.out; echo "scan: dependency-audit self-test FAILED (no vulnerability reported)" >&2; exit 1
	fi
	echo "dependency-audit self-test: ok ($$(grep -c '^jinja2' $(BUILD)/audit/selftest.out) jinja2 advisory line(s) reported)"

audit-superuser: ## S01-SEC-19 + SR-12: no TCP superuser session; [local] operator sessions only at init / in recorded windows
	$(need_docker)
	$(need_envfile)
	$(need_venv)
	test "$(STACK)" = gate || { echo "make: audit-superuser needs STACK=gate (connection logging is on only there)" >&2; exit 2; }
	mkdir -p $(ART)
	$(RUN) compose logs --no-color --no-log-prefix postgres > $(ART)/postgres-connections.log
	# SR-12: [local] superuser (operator) sessions are counted; outside container init they must fall in a
	# window recorded by `make inspector` ($(OPWIN)), else the audit fails. SR-22: only windows recorded
	# for THIS container are used; a file recorded for another container is ignored (fail closed).
	audit_cid="$$($(RUN) compose ps -aq postgres)"
	opwin_args=()
	if [[ -f $(OPWIN) ]]; then
	  if [[ -n "$$audit_cid" && "$$(head -n 1 $(OPWIN))" == "# container $$audit_cid" ]]; then
	    opwin_args=(--operator-windows $(OPWIN))
	  else
	    echo "audit-superuser: $(OPWIN) was recorded for another container; ignored (fail closed)"
	  fi
	fi
	$(VENV)/python -I infra/local/audit_pg_connections.py $(ART)/postgres-connections.log --operator-app-names psql \
	  "$${opwin_args[@]}"
