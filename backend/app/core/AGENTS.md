# app/core — configuration, vocabulary, errors, logging, security

The bottom layer: it imports nothing else from `app`, and everything else may
import it (`make architecture` enforces both).

## What lives here

- `config.py` — Pydantic Settings, read from the environment. A new setting
  goes here and into `.env.example`; code reads `settings.<group>.<name>`,
  never `os.environ`.
- `constants.py` — the project's enums: `ErrorCode`, `BankState`, `BatchStatus`,
  `TransactionType`, `SkipReason`, ... Domain words follow `GLOSSARY.md`.
  `CATEGORISABLE_TYPES` is the one rule for which types can carry a
  Category: test with `in`, filter with `.in_()`, never restate the list.
  `API_V1` is the API's path prefix: `app.main` mounts the API there and the
  refresh cookie's `Path` is built from it.
- `exceptions.py` — every typed error, on one of three planes (`UploadError`,
  `RowError`, `InvariantError`) or plain `AppError`.
- `logging.py`, `security.py`, `database.py` — structlog setup, hashing and
  tokens, the async session factory.

## Rules

- **A new error is three edits in one go**: an `ErrorCode` member, an
  exception class with `code`, `http_status` and a `message` written for the
  end user, and the raise site passing what identifies the input as keyword
  context. The standard is `docs/logging_and_errors.md` §5 — read it before
  adding or changing an error.
- A refusal (4xx) is raised, not logged beside the raise: the `AppError`
  handler logs it once. Its context reaches the client, so an auth reason
  never goes there (§3, §5).
- Settings, enums and helpers are imported from the package
  (`from app.core import settings, ErrorCode`), which re-exports them in
  `__init__.py` — add a new public name there. Errors are imported from
  `app.core.exceptions`.
- `database.py` sets `expire_on_commit=False`: objects stay readable after a
  commit, which the routers rely on when they build a response.
