# backend/ — the FastAPI service

A standalone uv project: its own `pyproject.toml`, `uv.lock`,
`.python-version` and `.venv`. The root `AGENTS.md` (working agreement,
security, roadmap) applies here too; this file holds the backend's
architecture and its mandatory references.

**Paths in this file and in every `AGENTS.md` under `backend/` are relative to
`backend/`** — the directory every Python tool runs from, and the one pytest,
ruff and coverage print paths against. `docs/…`, `GLOSSARY.md` and `.scratch/`
are at the repository root.

## Running it

From the repository root, `make` runs every target inside `backend/` (`make
help` lists them). Inside `backend/`, call the tools directly: `uv run pytest`,
`uv run alembic upgrade head`, `uv run fastapi dev app/main.py`. Either way
the settings read the one `.env` at the repository root (`app/core/config.py`),
which docker compose shares. Never read it; `.env.example` names the
variables.

## Architecture

1. **Separation of Concerns:** Strictly decouple layers:
   - `app/api/`: Endpoint definitions and routing. Every endpoint is served
     under `/api/v1` (see `app/api/AGENTS.md`).
   - `app/core/`: Configuration (Pydantic Settings), logging, security.
   - `app/models/`: SQLAlchemy database models.
   - `app/schemas/`: Pydantic data validation models.
   - `app/services/`: Business logic (parsing, calculations).
   - `app/ai/`: Agent definitions, prompts, and RAG logic.

   Imports point one way: `api → services → schemas | models → core`.
   `make architecture` enforces it with the import contracts in
   `pyproject.toml`; a broken contract is fixed in the import, and changing a
   contract is an architecture decision for the owner. **Before changing code
   in a package, read its `AGENTS.md`** — each one holds that package's rules
   and its entry points.
2. **Dependency Injection:** Use FastAPI's `Depends` for DB sessions and
   services to ensure testability.

## Testing — MANDATORY reference

**Read `docs/testing.md` and `tests/AGENTS.md` BEFORE writing or changing
tests** (plus `tests/test_data/AGENTS.md` for test data), or delegate to the
`test-writer` agent, which already follows it. The governing rule is the
*minimum* number of tests that still catches a regression — and a suite is only
finished once you have broken the code on purpose and confirmed the right test
fails. Tests isolate by transaction rollback and never delete data.
Three layers here: `tests/unit` (pure, no DB), `tests/integration` (real app + real
Postgres, no mocks) and e2e (Phase 4 compose smoke test, not yet present).
Statement-level behaviour is tested on the anonymised golden statements in
`tests/test_data/golden/`, which tests read and never modify; anything derived
from the owner's private exports follows the anonymisation rules in §5 of
`docs/testing.md` and is reviewed by the owner before commit. The private
exports themselves live in `tests/test_data/private/`: gitignored (`make
privacy-check` proves it). They may be read for analysis; nothing taken from
them reaches a committed path before it is anonymised.

## Logging & Error Handling — MANDATORY reference

**Read `docs/logging_and_errors.md` BEFORE writing or modifying any logging,
exception, or error-response code.** It is the single source of truth for this
project and overrides generic habits. In short: structured events with a stable
name plus fields (never f-strings); typed exceptions from
`app/core/exceptions.py` with a stable `ErrorCode` (never bare `ValueError`);
the three-tier `except` for loops over user data, so bugs surface with a
traceback instead of being swallowed as bad data; errors always identify the
offending input (row/line number) and never leak a stacktrace to the user.
