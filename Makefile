.PHONY: help setup install-hooks db-up db-down migrate run test coverage lint format fix typecheck architecture lock-check privacy-check check golden tickets

help: ## List the targets
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'

# --- Setup -------------------------------------------------------------------

setup: ## Fresh clone: deps (uv installs Python 3.14 if needed) + git hooks
	@uv sync
	@$(MAKE) install-hooks
	@echo "Done. Next: cp .env.example .env, fill it in, then 'make db-up migrate'."

install-hooks: ## pre-commit (ruff, hygiene, main guard) + commit-msg (gitlint)
	@uv run pre-commit install
	@uv run pre-commit install-hooks

# --- Local run ---------------------------------------------------------------

db-up: ## Start Postgres (+ adminer on :8080) from docker-compose.yml
	@docker compose up -d db adminer

db-down: ## Stop the compose services (data volume is kept)
	@docker compose stop

migrate: ## Apply all migrations to the database from .env
	@uv run alembic upgrade head

run: ## Dev server with reload; Swagger UI at http://127.0.0.1:8000/docs
	@uv run fastapi dev app/main.py

# --- Quality gates (the same commands CI runs) -------------------------------

test: ## Run the test suite (needs the database: make db-up migrate)
	@uv run pytest

coverage: ## Tests with branch coverage; fails under fail_under in pyproject.toml
	@uv run pytest --cov --cov-report=term

lint: ## ruff check + format check, no changes
	@uv run ruff check .
	@uv run ruff format --check .

format: ## ruff format
	@uv run ruff format .

fix: ## ruff check --fix + ruff format
	@uv run ruff check --fix .
	@uv run ruff format .

typecheck: ## ty check
	@uv run ty check

architecture: ## Import contracts in pyproject.toml ([tool.importlinter])
	@uv run lint-imports

lock-check: ## Fail if uv.lock is out of date with pyproject.toml
	@uv lock --check

# A path inside the private directory, not a real file: git answers from the
# ignore rules alone, so this works on CI where the directory does not exist.
PRIVATE_PROBE := backend/tests/test_data/private/__privacy_probe__

privacy-check: ## Fail unless git ignores the owner's real statements
	@git check-ignore -v $(PRIVATE_PROBE) || { \
		echo "privacy-check: $(dir $(PRIVATE_PROBE)) is NOT ignored by git:" \
			"the real statements could be committed. Fix .gitignore."; \
		exit 1; }

check: lock-check privacy-check lint architecture typecheck coverage ## Everything CI checks, locally

# --- Test data -------------------------------------------------------------

golden: ## Regenerate the golden household from tests/test_data/private (prints counts only)
	@uv run python scripts/regenerate_golden.py tests/test_data/private

# --- Local tickets -----------------------------------------------------------

tickets: ## Local tickets in .scratch/ as a table; FEATURE=<slug> for one feature
	@scripts/tickets.sh $(FEATURE)
