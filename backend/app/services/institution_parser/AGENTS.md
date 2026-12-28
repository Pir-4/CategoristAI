# app/services/institution_parser — reading one bank's export

Turns the rows of a statement into unsaved Transactions. Pure: no session, no
web framework (`make architecture`). Its interface is
`parse_statement(parsed_csv, account) -> ParseOutcome`, plus `products_for`
for validating an Account's Product at creation and `supported_institutions`,
which `GET /institutions` offers to the UI. All three read one registry.

## How it is built

- `base.py` — `StatementFormat`, the seam: one export layout answers
  `matches(header)`, `skip_reason(row)` and `to_transaction(row)`.
  `parse_rows` owns the loop, the row bookkeeping (`raw_data`,
  `statement_position`) and the three-tier `except` — the reference
  implementation for any loop over user data.
  Also `InstitutionSpec` and `Product`, what a bank declares about itself.
- `factory.py` — the registry of banks (`_INSTITUTIONS`); picks the
  institution's format from the header, once per file; an unknown header
  fails the file once, not every row.
- `revolut.py` — two formats (account export, savings-vault export), their
  row models and Revolut's `SPEC`.

## Adding a bank or a format

1. A row model (pydantic, field aliases = the file's column names) and a
   `StatementFormat` subclass in the institution's own module.
2. For a bank: a member of the `Institution` enum, and a `SPEC` in its module,
   added to `_INSTITUTIONS` in `factory.py`. The UI's form needs no edit. The
   `SPEC` declares:
   - `institution` and `name` — the enum value and the bank's display name;
   - `currencies` — what the form offers. Creation accepts any `Currency`, so a
     bank that lacks one of them needs that check added with it;
   - `products` — each `name` spelled exactly as the export's own column
     spells it, and its `alias_pattern`: how the bank's *other* statements name
     an Account of that Product, with `{currency}` and `{name}` to fill in
     (`"{currency} {name}"` for a Revolut pocket). Leave it out unless real
     statements show a convention: a wrong Alias silently makes somebody
     else's transfer internal;
   - `formats` — its `StatementFormat`s, tried in order.

   For a new format of a known bank: add it to that bank's `formats`.
3. Row cases in a table like `tests/test_data/revolut_cases.py`, and a golden
   statement for anything only a whole file shows (`tests/test_data/AGENTS.md`).

## Rules

- A format **reads** a row; it does not decide what the row means across
  Accounts. Every transfer leaves here as `EXTERNAL_TRANSFER`; the statement
  reader promotes it to internal (ADR-0004), once for every bank.
- Decide before validating: `skip_reason` drops another Product's rows before
  the rest of the row is validated, so the owner is never blamed for rows we
  were not going to import.
- A row that is wrong raises a typed `RowError` (collected, the import goes
  on); a file that is wrong raises an `UploadError` (the upload stops); an
  unknown value raises rather than defaulting — never return it as a skip.
- Money is never guessed: an ambiguous amount (`1,234`) fails validation with
  the row named.
