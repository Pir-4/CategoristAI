# app/models — SQLAlchemy models

The schema of record. Imports only `app.core`; `app.schemas` is a sibling it
never imports (`make architecture`).

## Rules

- **Every model change ships with a migration** in the same commit — see
  `migrations/AGENTS.md`. `alembic check` in CI fails on any drift.
- **An enum column is `StrEnumType(EnumClass, length)`**, never
  `String(n)`. A plain string column hands back `str`, and the balance rules
  compare with `is` and set membership, which then quietly count the wrong
  money. `types.py` explains the failure.
- **Statement dates are naive** (`DateTime(timezone=False)`): a bank prints
  wall-clock time with no zone. Timestamps we create (`created_at`,
  `confirmed_at`) are tz-aware.
- **One fact, one place.** Whether a row is confirmed is read from its
  Upload Batch's status, not copied onto the row; a Balance is derived, never
  stored (ADR-0001); what makes two rows the same Transaction is
  `TRANSACTION_IDENTITY`, which builds the unique constraint and the
  duplicate check alike.
- Docstrings on columns say what the field *means* in `GLOSSARY.md` terms —
  Reported Balance, Bank State, Status — and why it is shaped this way.
- A field is added when its use is designed, not in passing for an unrelated
  problem.
