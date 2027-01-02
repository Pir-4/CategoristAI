.PHONY: help setup install-hooks db-up db-down migrate run test coverage lint format fix typecheck architecture lock-check privacy-check check golden tickets \
	web-install web-dev web-build web-typecheck web-lint web-fix web-test client client-check \
	prod-deploy prod-up prod-down prod-backup prod-restore prod-status

# The backend is a standalone uv project in backend/: every Python tool runs
# from there, where its pyproject.toml, uv.lock and imports resolve. Targets
# keep their names and run from the root as before.
BACKEND := cd backend &&

# The frontend is a standalone pnpm project in frontend/. Every web-* target
# runs a script from frontend/package.json: the same `pnpm <script>` that CI
# runs. pnpm switches itself to the version pinned in that file's
# packageManager field.
FRONTEND := cd frontend &&

help: ## List the targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

# --- Setup -------------------------------------------------------------------

setup: ## Fresh clone: backend + frontend deps, git hooks (needs uv, Node 22, pnpm)
	@$(BACKEND) uv sync
	@$(MAKE) web-install
	@$(MAKE) install-hooks
	@echo "Done. Next: cp .env.example .env, fill it in, then 'make db-up migrate'."

install-hooks: ## pre-commit (ruff, Biome, hygiene, main guard) + commit-msg (gitlint)
	@$(BACKEND) uv run pre-commit install
	@$(BACKEND) uv run pre-commit install-hooks

# --- Local run ---------------------------------------------------------------

db-up: ## Start Postgres (+ adminer on :8080) from docker-compose.yml
	@docker compose up -d db adminer

db-down: ## Stop the compose services (data volume is kept)
	@docker compose stop

migrate: ## Apply all migrations to the database from .env
	@$(BACKEND) uv run alembic upgrade head

run: ## Dev server with reload; Swagger UI at http://127.0.0.1:8000/api/v1/docs
	@$(BACKEND) uv run fastapi dev app/main.py

# --- The app with real data (scripts/prod.sh) --------------------------------
# Its own containers, database and secrets, apart from everything above.

prod-deploy: ## Real data: build main, back up, migrate, start
	@scripts/prod.sh deploy

prod-up: ## Real data: start the deployed version
	@scripts/prod.sh up

prod-down: ## Real data: back up and stop
	@scripts/prod.sh down

prod-backup: ## Real data: back up now, checked by restoring it
	@scripts/prod.sh backup

prod-restore: ## Real data: replace everything with a backup; FILE=path/to.dump
	@scripts/prod.sh restore "$(FILE)"

prod-status: ## Real data: what runs, and the last backup
	@scripts/prod.sh status

# --- Quality gates (the same commands CI runs) -------------------------------

test: ## Run the test suite (needs the database: make db-up migrate)
	@$(BACKEND) uv run pytest

coverage: ## Tests with branch coverage; fails under fail_under in backend/pyproject.toml
	@$(BACKEND) uv run pytest --cov --cov-report=term

lint: web-lint ## Both halves, no changes: ruff check + format check, Biome
	@$(BACKEND) uv run ruff check .
	@$(BACKEND) uv run ruff format --check .

format: ## ruff format (backend only; `make fix` formats both halves)
	@$(BACKEND) uv run ruff format .

fix: web-fix ## Both halves: ruff check --fix + ruff format, Biome --write
	@$(BACKEND) uv run ruff check --fix .
	@$(BACKEND) uv run ruff format .

typecheck: ## ty check
	@$(BACKEND) uv run ty check

architecture: ## Import contracts in backend/pyproject.toml ([tool.importlinter])
	@$(BACKEND) uv run lint-imports

lock-check: ## Fail if backend/uv.lock is out of date with backend/pyproject.toml
	@$(BACKEND) uv lock --check

# A path inside the private directory, not a real file: git answers from the
# ignore rules alone, so this works on CI where the directory does not exist.
PRIVATE_PROBE := backend/tests/test_data/private/__privacy_probe__

#
# -q decides: with -v git also exits 0 when the last matching rule is a
# negation (!pattern), i.e. when the path is NOT ignored. -v only prints the
# rule that matched.
privacy-check: ## Fail unless git ignores the owner's real statements
	@git check-ignore -q $(PRIVATE_PROBE) && git check-ignore -v $(PRIVATE_PROBE) || { \
		echo "privacy-check: $(dir $(PRIVATE_PROBE)) is NOT ignored by git:" \
			"the real statements could be committed. Fix .gitignore."; \
		exit 1; }

check: lock-check privacy-check lint architecture typecheck coverage web-typecheck web-test web-build client-check ## Everything CI checks, locally, both halves

# --- Frontend (frontend/, pnpm) ---------------------------------------------

# Every frontend gate depends on web-install: a frozen install, which fails on
# a stale pnpm-lock.yaml the way lock-check does on a stale uv.lock.
web-install: ## Install frontend deps from pnpm-lock.yaml; fails if the lock is stale
	@$(FRONTEND) pnpm install --frozen-lockfile

web-dev: web-install ## Vite dev server on http://localhost:5173; /api goes to `make run`
	@$(FRONTEND) pnpm dev

web-build: web-install ## Production build into frontend/dist
	@$(FRONTEND) pnpm build

web-typecheck: web-install ## tsc --noEmit (strict)
	@$(FRONTEND) pnpm typecheck

web-lint: web-install ## Biome check (lint + format + imports), no changes
	@$(FRONTEND) pnpm lint

web-fix: web-install ## Biome check --write
	@$(FRONTEND) pnpm fix

web-test: web-install ## Vitest, once (frontend unit tests)
	@$(FRONTEND) pnpm test

# The API client is generated from the backend's OpenAPI (ADR-0006): the
# document is exported from the app without starting the server, then
# openapi-typescript turns it into types. Both files are committed.
CLIENT_DIR := frontend/src/api/generated

client: web-install ## Regenerate the API client from the backend's OpenAPI
	@$(BACKEND) uv run python -m scripts.export_openapi ../$(CLIENT_DIR)/openapi.json
	@$(FRONTEND) pnpm --silent generate

# Compares with the index, not HEAD: a regenerated client that is staged
# passes locally, and on CI the index is the commit. An untracked file fails
# too: a generated file that was never added is as stale as a changed one.
client-check: client ## Fail if the committed API client differs from what the backend generates
	@git diff --quiet -- $(CLIENT_DIR) \
		&& test -z "$$(git ls-files --others --exclude-standard -- $(CLIENT_DIR))" || { \
		git status --short -- $(CLIENT_DIR); \
		git --no-pager diff --stat -- $(CLIENT_DIR); \
		echo "client-check: the API client is out of date with the backend's schemas." \
			"Run 'make client' and commit $(CLIENT_DIR)."; \
		exit 1; }

# --- Test data -------------------------------------------------------------

golden: ## Regenerate the golden household from backend/tests/test_data/private (prints counts only)
	@$(BACKEND) uv run python scripts/regenerate_golden.py tests/test_data/private

# --- Local tickets -----------------------------------------------------------

tickets: ## Local tickets in .scratch/ as a table; FEATURE=<slug> for one feature
	@scripts/tickets.sh $(FEATURE)
