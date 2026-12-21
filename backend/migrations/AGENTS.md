# migrations — Alembic

The schema's history. CI applies every migration to a fresh Postgres, walks
`downgrade base` and back up, then runs `alembic check` against the models —
a migration is done when all three pass locally too.

## Writing one

1. Change the models, then `uv run alembic revision --autogenerate -m "<what>"`.
2. **Read the generated file before keeping it.** Autogenerate leaves
   constraints unnamed and orders operations so that the downgrade fails;
   name every constraint and index, and fix the order by hand.
3. Write a real `downgrade()`: it must restore the previous schema, not
   `pass`.
4. A change that rewrites data (a type change, a rename, a backfill) states in
   the file's docstring what happens to rows that already exist.
5. `uv run alembic upgrade head`, `uv run alembic downgrade -1`,
   `uv run alembic upgrade head`, `uv run alembic check` — all clean.

The development database is yours to migrate freely; data on the Raspberry Pi
is not, so a migration that loses data is a design discussion with the owner,
not a step.
