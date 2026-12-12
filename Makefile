# Revenue OS — command contract (blueprint §15.4; ROS-001, plus the CI parts of ROS-009).
# Owner: SRE/Platform agent. Local and CI profiles only: nothing here deploys, provisions cloud
# resources, sends messages or uses real data. Run `make help` for the list.
#
# Variables
#   STACK=local|gate   local = developer stack (revenueos-local, port 55432, volume revenueos_local_pgdata)
#                      gate  = dedicated gate/CI DB (revenueos-gate, port 55433, volume revenueos_gate_pgdata,
#                              connection logging on). CI uses STACK=gate.
#   DB=dev|test        database for migrate / seed / api (revenueos | revenueos_test). Tests always use test.
#   GATE=1             gate mode for test / test-security: REVENUEOS_REQUIRE_IMPLEMENTATION=1, so a missing
#                      implementation is a hard error (exit 4), never a skip.
#   GITLEAKS=path      gitleaks binary (default: .tools/bin/gitleaks from `make tools`, else PATH)
#
# Every target checks its prerequisites first and stops with exit 2 and a one-line reason.
# There is deliberately NO reset/clean target and `down` never removes volumes (blueprint §15.4).
# Credentials: local placeholders from infra/local/.env only, read through infra/local/run-with-env.sh,
# which never passes the superuser credentials to any command except `docker compose` itself (A-13).

SHELL := bash
.SHELLFLAGS := -euo pipefail -c
.ONESHELL:
.DEFAULT_GOAL := help
MAKEFLAGS += --no-builtin-rules

STACK ?= local
DB ?= dev
GATE ?= 0

UV_VERSION := 0.11.32
PYTHON_VERSION := 3.13
TOOLS_BIN := .tools/bin
GITLEAKS ?= $(if $(wildcard $(TOOLS_BIN)/gitleaks),$(TOOLS_BIN)/gitleaks,gitleaks)
ACTIONLINT ?= $(if $(wildcard $(TOOLS_BIN)/actionlint),$(TOOLS_BIN)/actionlint,actionlint)

ENVRUN := infra/local/run-with-env.sh --stack $(STACK)
GATE_ENVRUN := infra/local/run-with-env.sh --stack gate
UVRUN := uv run --locked --no-sync
ART := tests/artifacts
BUILD := build
OWNER_DSNS := -u REVENUEOS_MIGRATION_DATABASE_URL -u REVENUEOS_TEST_MIGRATION_DATABASE_URL
GATE_FLAG := $(if $(filter 1,$(GATE)),REVENUEOS_REQUIRE_IMPLEMENTATION=1,)
TYPECHECK_SRC := packages/contracts/src packages/persistence/src $(wildcard apps/api/src)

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
	test -x .venv/bin/python || { echo "make: root .venv missing; run 'make bootstrap'" >&2; exit 2; }
endef
define need_testvenv
	test -x tests/.venv/bin/pytest || { echo "make: tests/.venv missing; run 'make bootstrap'" >&2; exit 2; }
endef
define need_postgres
	$(ENVRUN) compose ps --status running --services 2>/dev/null | grep -qx postgres \
	  || { echo "make: PostgreSQL ($(STACK) stack) is not running; run 'make up STACK=$(STACK)'" >&2; exit 2; }
endef

.PHONY: help bootstrap tools up down migrate seed inspector api demo test test-security gate-a07 \
        gate-a07-db gate-down lint typecheck sbom scan scan-pins scan-secrets scan-deps audit-superuser

help: ## List targets
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-15s %s\n", $$1, $$2}'

bootstrap: ## Install pinned Python deps from uv.lock (root .venv) and the QA venv (tests/.venv); never upgrades
	$(need_uv)
	uv sync --locked --all-packages --all-extras
	uv venv --allow-existing --python $(PYTHON_VERSION) tests/.venv
	# QA venv: tests/requirements-test.txt pins, constrained to the versions in uv.lock so both agree.
	mkdir -p $(BUILD)
	uv export --locked --all-packages --all-extras --no-emit-local --no-hashes --format requirements.txt \
	  -o $(BUILD)/lock-constraints.txt >/dev/null
	uv pip install --python tests/.venv/bin/python -c $(BUILD)/lock-constraints.txt -r tests/requirements-test.txt
	uv pip install --python tests/.venv/bin/python -c $(BUILD)/lock-constraints.txt -e packages/contracts
	echo "bootstrap: Python done. JS (pnpm) dependencies: not applicable until S06."

tools: ## Download pinned, SHA-256-verified gitleaks and actionlint into .tools/bin
	.github/scripts/install_tool.sh gitleaks $(TOOLS_BIN)
	.github/scripts/install_tool.sh actionlint $(TOOLS_BIN)

up: ## Start PostgreSQL (STACK=local|gate) and wait until healthy
	$(need_docker)
	$(need_envfile)
	$(ENVRUN) compose up -d --wait --wait-timeout 180 postgres
	$(ENVRUN) compose ps

down: ## Stop the stack; named volumes (your data) are KEPT
	$(need_docker)
	$(need_envfile)
	$(ENVRUN) compose --profile workflow down

migrate: ## Apply Alembic migrations as revenueos_owner (DB=dev|test)
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(need_postgres)
	$(ENVRUN) --db $(DB) $(UVRUN) revenueos-migrate upgrade head
	$(ENVRUN) --db $(DB) $(UVRUN) revenueos-migrate current

seed: ## Create/converge the synthetic tenants as revenueos_owner (DB=dev|test); ids -> infra/local/.state/
	$(need_envfile)
	$(need_venv)
	$(need_docker)
	$(need_postgres)
	mkdir -p infra/local/.state
	$(ENVRUN) --db $(DB) $(UVRUN) revenueos-seed --env-file infra/local/.state/seed-$(STACK)-$(DB).env
	echo "seed: ids written to infra/local/.state/seed-$(STACK)-$(DB).env"

inspector: ## Provision the D-06 read-only inspector on revenueos_test (after the LAST migration; ADR-Q2)
	$(need_envfile)
	$(need_docker)
	$(need_postgres)
	test -x tests/fixtures/create_inspector_role.sh || { echo "make: tests/fixtures/create_inspector_role.sh missing" >&2; exit 2; }
	$(ENVRUN) --db test --profile test --inspector tests/fixtures/create_inspector_role.sh

api: ## Run the API (apps/api, `revenueos-api`) as revenueos_app against DB=dev|test
	$(need_envfile)
	$(need_venv)
	test -f apps/api/pyproject.toml || { echo "make: BLOCKED: apps/api does not exist yet (ROS-005/006)" >&2; exit 2; }
	test -x .venv/bin/revenueos-api || { echo "make: revenueos-api not installed; run 'make bootstrap'" >&2; exit 2; }
	$(need_docker)
	$(need_postgres)
	$(ENVRUN) --db $(DB) env $(OWNER_DSNS) uv run --locked --no-sync --project apps/api revenueos-api

demo: ## Deterministic S01 demo (scripts/demo, ROS-009)
	# TODO(ROS-009): scripts/demo is owned by the ROS-009 demo work; this target only delegates to it.
	test -x scripts/demo || { echo "make: BLOCKED: scripts/demo does not exist yet (TODO ROS-009)" >&2; exit 2; }
	$(need_envfile)
	$(ENVRUN) --db $(DB) env $(OWNER_DSNS) scripts/demo

test: ## Unit + integration: contracts, persistence (DB), api unit tests, QA suite in tests/ (GATE=1 for gate mode)
	$(need_envfile)
	$(need_venv)
	$(need_testvenv)
	$(need_docker)
	$(need_postgres)
	mkdir -p $(ART)
	# Every suite runs even if an earlier one fails; the target fails if ANY suite failed.
	failed=()
	echo "== test: packages/contracts"
	$(UVRUN) pytest -c packages/contracts/pyproject.toml packages/contracts/tests -q || failed+=(contracts)
	echo "== test: packages/persistence (revenueos_test on the $(STACK) stack; downgrades/upgrades it)"
	$(ENVRUN) --db test --profile test $(UVRUN) pytest -c packages/persistence/pyproject.toml packages/persistence/tests -q \
	  || failed+=(persistence)
	if compgen -G 'apps/api/tests/test_*.py' >/dev/null; then
	  echo "== test: apps/api"
	  $(ENVRUN) --db test --profile test env $(OWNER_DSNS) $(UVRUN) pytest -c apps/api/pyproject.toml apps/api/tests -q \
	    || failed+=(api)
	else
	  echo "== test: apps/api: no tests present (apps/api/tests/test_*.py) - nothing run"
	fi
	echo "== test: QA suite tests/ $(if $(GATE_FLAG),(GATE MODE),(dev mode: unavailable implementation is skipped))"
	$(ENVRUN) --db test --profile test env $(OWNER_DSNS) $(GATE_FLAG) \
	  tests/.venv/bin/pytest tests -v -rA --junitxml=$(ART)/s01-junit.xml 2>&1 | tee $(ART)/s01-pytest.log || failed+=(qa)
	if (( $${#failed[@]} )); then echo "make test: FAILED suites: $${failed[*]}" >&2; exit 1; fi
	echo "make test: all suites passed"

test-security: ## Security + CI rows (tests/security, tests/ci) from the S01 security test list (GATE=1 for gate mode)
	$(need_envfile)
	$(need_testvenv)
	mkdir -p $(ART)
	$(ENVRUN) --db test --profile test env $(OWNER_DSNS) $(GATE_FLAG) \
	  tests/.venv/bin/pytest tests/security tests/ci -rA --junitxml=$(ART)/security-junit.xml 2>&1 | tee $(ART)/security-pytest.log

gate-a07: ## A-07 GATE on a fresh dedicated DB: migrate from blank -> seed -> inspector -> API -> QA rows -> superuser audit
	$(need_envfile)
	$(need_docker)
	$(need_uv)
	$(GATE_ENVRUN) --db test --profile test --inspector infra/local/gate-a07.sh full

gate-a07-db: ## Steps 1-8 of gate-a07 only (DB preparation + S01-SEC-16 role checks). NOT a gate run.
	$(need_envfile)
	$(need_docker)
	$(need_uv)
	$(GATE_ENVRUN) --db test --profile test --inspector infra/local/gate-a07.sh db-only

gate-down: ## Stop the gate stack (volume revenueos_gate_pgdata is kept; remove it yourself for a fresh gate)
	$(need_docker)
	$(need_envfile)
	$(GATE_ENVRUN) compose down

lint: ## Ruff (rules in pyproject.toml) over the whole repository
	$(need_venv)
	$(UVRUN) ruff --version
	$(UVRUN) ruff check .

typecheck: ## mypy --strict over shipped source (contracts, persistence, apps/api when present)
	$(need_venv)
	$(UVRUN) mypy --version
	$(UVRUN) mypy $(TYPECHECK_SRC)

sbom: ## CycloneDX 1.5 SBOM of the runtime dependency set from uv.lock -> build/sbom/
	$(need_uv)
	mkdir -p $(BUILD)/sbom
	uv export --locked --all-packages --no-dev --preview-features sbom-export --format cyclonedx1.5 -o $(BUILD)/sbom/revenueos-runtime.cdx.json >/dev/null
	python3 -I -c "import json,sys; d=json.load(open(sys.argv[1])); assert d['bomFormat']=='CycloneDX'; \
	print(f\"sbom: {sys.argv[1]}: CycloneDX {d['specVersion']}, {len(d['components'])} components\")" \
	  $(BUILD)/sbom/revenueos-runtime.cdx.json

scan: scan-pins scan-secrets scan-deps ## All supply-chain scans: pins, secrets, dependencies (each with a self-test)

scan-pins: ## S01-SEC-75 digest/SHA pin check + no `down -v`; plus the superuser-audit tool self-test
	echo "== scan-pins: pin-check self-test, then repository"
	python3 -I .github/scripts/check_pins.py --self-test
	python3 -I .github/scripts/check_pins.py
	echo "== scan-pins: superuser-use audit tool self-test (S01-SEC-19)"
	python3 -I infra/local/audit_pg_connections.py --self-test

scan-secrets: ## S01-SEC-73 gitleaks (pinned 8.30.1, `make tools`) over all history + self-test
	GITLEAKS=$(GITLEAKS) .github/scripts/secret_scan.sh

scan-deps: ## S01-SEC-74 lock freshness + pip-audit (hash-pinned uv.lock; QA requirements) + self-test
	$(need_uv)
	$(need_venv)
	mkdir -p $(BUILD)/audit
	uv lock --check
	uv export --locked --all-packages --all-extras --no-emit-local --format requirements.txt \
	  -o $(BUILD)/audit/requirements-locked.txt >/dev/null
	$(UVRUN) pip-audit --strict --require-hashes --disable-pip -r $(BUILD)/audit/requirements-locked.txt
	# tests/requirements-test.txt has exact pins but no hashes yet (QA-owned; see ROS-001 report GAPS).
	$(UVRUN) pip-audit --strict --disable-pip --no-deps -r tests/requirements-test.txt
	echo "== scan: dependency-audit self-test: a known-vulnerable pin (generated now, never installed) must fail"
	printf 'jinja2==2.10\n' > $(BUILD)/audit/selftest-vulnerable.txt
	if $(UVRUN) pip-audit --disable-pip --no-deps -r $(BUILD)/audit/selftest-vulnerable.txt >$(BUILD)/audit/selftest.out 2>&1; then
	  cat $(BUILD)/audit/selftest.out; echo "scan: dependency-audit self-test FAILED (no vulnerability reported)" >&2; exit 1
	fi
	echo "dependency-audit self-test: ok ($$(grep -c '^jinja2' $(BUILD)/audit/selftest.out) jinja2 advisory line(s) reported)"

audit-superuser: ## S01-SEC-19: fail if the superuser had any TCP session on the STACK=gate DB (needs connection logging)
	$(need_docker)
	$(need_envfile)
	test "$(STACK)" = gate || { echo "make: audit-superuser needs STACK=gate (connection logging is on only there)" >&2; exit 2; }
	mkdir -p $(ART)
	$(ENVRUN) compose logs --no-color --no-log-prefix postgres > $(ART)/postgres-connections.log
	python3 -I infra/local/audit_pg_connections.py $(ART)/postgres-connections.log
