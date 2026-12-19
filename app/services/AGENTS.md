# app/services — business logic

Everything that decides something. Imports `app.schemas`, `app.models` and
`app.core`; never `app.api` (`make architecture`).

## The deep modules — start here

| Need | Interface | Notes |
|---|---|---|
| a row the caller owns | `ownership.owned_account / owned_batch / owned_transaction / owned_category / owned_accounts / owned_transactions / owned_categories` | raises the typed not-found; somebody else's id reads as missing |
| what an Account is worth, and where it disagrees with the bank | `balance_calculator.read_chain(transactions, as_of)` | pure; sorts into Balance Chain order itself |
| a statement file read into Transactions | `statement_reader.read_statement(content, account, accounts)` | pure; decides Internal Transfers (ADR-0004) |
| reading one bank's rows | `institution_parser.parse_statement(csv, account)` | see `institution_parser/AGENTS.md` |
| idempotent re-upload | `transaction_identity.number_occurrences / split_duplicates` | built from `TRANSACTION_IDENTITY` |
| the Draft lifecycle | `upload_service.create_draft / read_batch / confirm_draft / discard_draft` | ADR-0002 |

Reuse these before writing a query or a calculation of your own: a second
copy of an ownership check or of the chain order is the bug this layout
exists to prevent.

## Rules

- **Signatures read `(session, user, <id>, <data>)`.** A function reaching a
  row by id gets it from `ownership`, never with its own
  `.join(Account).where(Account.user_id == ...)`.
- **The function that owns the user's action commits, once, last.** Helpers it
  calls `flush()`; a commit in the middle leaves half an action behind (a
  Draft with no figures blocks the next upload).
- **Pure modules stay pure.** `balance_calculator`, `statement_reader` and
  `institution_parser` take no session and import no web framework (`make
  architecture`), so their rules are tested without a database — keep new
  arithmetic and statement rules on that side.
- **A refusal is `raise TypedError(context)`**, with no log line beside it;
  lifecycle logs (`*.started`, `*.done`, counters, `duration_ms`) stay. Read
  `docs/logging_and_errors.md` before writing any log or error.
- Domain words come from `GLOSSARY.md`, and ADRs in `docs/adr/` record
  decisions not to re-open in passing.
