.PHONY: help setup install-hooks db-up db-down migrate run test coverage lint format fix typecheck architecture lock-check privacy-check check golden tickets

# The backend is a standalone uv project in backend/: every Python tool runs
# from there, where its pyproject.toml, uv.lock and imports resolve. Targets
# keep their names and run from the root as before.
BACKEND := cd backend &&

help: ## List the targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

# --- Setup -------------------------------------------------------------------

setup: ## Fresh clone: deps (uv installs Python 3.14 if needed) + git hooks
	@$(BACKEND) uv sync
	@$(MAKE) install-hooks
	@echo "Done. Next: cp .env.example .env, fill it in, then 'make db-up migrate'."

install-hooks: ## pre-commit (ruff, hygiene, main guard) + commit-msg (gitlint)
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

# --- Quality gates (the same commands CI runs) -------------------------------

test: ## Run the test suite (needs the database: make db-up migrate)
	@$(BACKEND) uv run pytest

coverage: ## Tests with branch coverage; fails under fail_under in backend/pyproject.toml
	@$(BACKEND) uv run pytest --cov --cov-report=term

lint: ## ruff check + format check, no changes
	@$(BACKEND) uv run ruff check .
	@$(BACKEND) uv run ruff format --check .

format: ## ruff format
	@$(BACKEND) uv run ruff format .

fix: ## ruff check --fix + ruff format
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

check: lock-check privacy-check lint architecture typecheck coverage ## Everything CI checks, locally

# --- Test data -------------------------------------------------------------

golden: ## Regenerate the golden household from backend/tests/test_data/private (prints counts only)
	@$(BACKEND) uv run python scripts/regenerate_golden.py tests/test_data/private

# --- Local tickets -----------------------------------------------------------

tickets: ## Local tickets in .scratch/ as a table; FEATURE=<slug> for one feature
	@scripts/tickets.sh $(FEATURE)
