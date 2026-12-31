# app/services — business logic

Everything that decides something. Imports `app.schemas`, `app.models` and
`app.core`; never `app.api` (`make architecture`).

## The deep modules — start here

| Need | Interface | Notes |
|---|---|---|
| a row the caller owns | `ownership.owned_account / owned_batch / owned_transaction / owned_category / owned_accounts / owned_transactions / owned_categories / owned_category_group(s)` | raises the typed not-found; somebody else's id reads as missing |
| what an Account is worth, and where it disagrees with the bank | `balance_calculator.read_chain(transactions, as_of)` | pure; sorts into Balance Chain order itself |
| the confirmed Balance of every Account | `balance_service.list_balances` | a fixed number of queries; `has_history` tells "nothing confirmed yet" from zero |
| the order Transactions are read in | `balance_calculator.newest_purchase_first` | pure; by Purchase Day, ties as the Balance Chain backwards; an Account's history and the transaction list share it |
| the money Statistics are made of | `filing_service.money_that_counts(user, types)` | the one rule: confirmed, not reverted, not made before the Filing Start; `without_category` narrows it, and `left_to_file` that. A Reimbursed Purchase is no Transaction: `statistics_service._reimbursed` applies the Filing Start to it |
| what is left to file | `filing_service.left_to_file / count_left_to_file` | the one rule, behind the list (`transaction_service.get_transactions(uncategorised=True)`) and the number beside each Account |
| the figures of the Statistics page | `statistics_service.read_statistics(session, user, query, today)`; the arithmetic in `statistics_calculator.read_period`; the columns of a year, a month and a week in `statistics_periods` (`period_of`), and how far the page goes back and on in its `Reach`, built by `read_reach` | the last two modules are pure. Each source of money is a reader in `_read_money`; what is left out of `Shown` is in no figure, which is how `_read_shown` switches off what the query's `StatisticsSwitches` name; a new endpoint's query extends that schema, and its function starts from `_read_basis` |
| what one figure of that page is made of | `statistics_service.read_entries`; the choice in `statistics_calculator.read_entries` | the pieces the figure's own `Line` was added up from, so there is no second rule. A piece of `Money` names its source: a Transaction, a Reimbursed Purchase, the remainder of a Reimbursement, or a part of a Spread Payment, whose parts in one figure are one entry (`EntryKind`) |
| what a month is compared to, what differs, and how spending runs day by day | `statistics_service.read_comparison`; the arithmetic in `statistics_comparison.compare_month`, and how far the data goes in its `read_data_through`, which the figures of a period carry too | `statistics_comparison` is pure: it is told which Accounts have something to file (`filing_service.fileable_accounts`, by the rows) and the day each is reconciled through (`balance_service.reconciled_days`): the rest hold nobody back |
| a Spread Payment by its parts ("spread") or whole ("as paid") | the money: `StatisticsSwitches.spread` in `_read_money`, with `filing_service.spread_payments`; the parts: `statistics_spread.day_parts`; which of them count: `statistics_calculator.what_counts` | every figure is read from `what_counts`, so a new calculation starts there too. An Account without a Filing Start, and the pages when none has one, begin with the first part when it is before the first money. Which months are full is told by the Account's first Transaction, never by a part or a purchase (`statistics_comparison._whole_from`) |
| one Account's confirmed Transactions, the newest first | `balance_service.account_history` | the rows its Balance counts, and the reverted ones; no Draft's |
| a statement file read into Transactions | `statement_reader.read_statement(content, account, accounts)` | pure; decides Internal Transfers by the rule below |
| whether a transfer is internal | `internal_transfers.other_end_names / transfer_type` | pure; the one rule (ADR-0004), for a file being read and for saved transfers alike |
| what a change of Aliases does to saved transfers | `alias_service.preview_aliases / apply_aliases` | the two share the code that decides; a transfer in a Reimbursement that would become internal refuses the change whole; one with a Category does too, unless the request carries the owner's agreement (`AliasAgreement`) to the filing the preview showed |
| the names external transfers carry, to pick Aliases from | `alias_service.list_names` | all statements or one Batch; counted on every call; `is_outside` marks an Outside Name |
| the owner's word that a name is no Account of theirs | `alias_service.mark_outside` | decides about no transfer; `apply_aliases` forgets it for a name it gives to an Account |
| which banks, currencies and Products an Account can have | `institution_parser.supported_institutions / products_for` | one registry, shared with the import |
| reading one bank's rows | `institution_parser.parse_statement(csv, account)` | see `institution_parser/AGENTS.md` |
| whether a Reimbursement is settled, and whether a change may leave it so | `settlement.settle(transfer_amounts, purchase_amounts)` | pure; every write that moves the totals asks it about the *proposed* amounts before writing |
| a Transaction's Status | `settlement.status_of(has_category=, settled=)` | the one rule: a Category, or a settled Reimbursement |
| a Category something new may be filed under | `category_service.usable_category` | mine and not archived; Transactions and Reimbursed Purchases alike |
| the headings over Categories | `category_group_service.*`; which one a Category is in is written by `category_service` | a write that refers to a group reads it with `owned_category_group(..., for_key_share=True)`, so it cannot be deleted under it |
| the order the owner put Accounts, Category Groups or Categories in | `arrangement.place(rows, moved, before_id)` behind `place_account / place_group / place_category` | pure; numbers the whole list; a null `position` is one nobody placed yet, listed after the placed ones by the default order: main Accounts before savings (`institution_parser.product_rank`), the rest by name |
| the months a payment covers (Spread Payment) | written by `transaction_service.update_transaction` as `Transaction.spread` | only with a Category: whatever else clears one clears it too (`alias_service`), and what hands one over hands it over (`missing_payments`) |
| Reimbursements and their purchases | `reimbursement_service.*`; `check_transfer_edit` for `PATCH /transactions` on a grouped transfer; `settled_ids` for a query over Transactions | ADR-0005 |
| idempotent re-upload | `transaction_identity.number_occurrences / split_duplicates` | built from `TRANSACTION_IDENTITY`; a pending payment is recognised under another name too, as the bank may rename it when it books it |
| what a later statement says of a pending payment | `bank_updates.is_news / with_updates / apply_updates` | kept beside the Draft as `BankUpdate`; read on copies, written to the Transaction when the Batch is confirmed |
| a pending payment a later statement should have and does not | `missing_payments.ask_about_missing / with_answers / apply_answers` | asked beside the Draft as `MissingPayment`, gone with it; any new figure read from a Draft goes through `with_answers` too |
| every Account with the Draft it has open | `account_service.list_accounts`; `upload_service.open_drafts(session, account_ids)` | one query for all of them |
| the Draft lifecycle | `upload_service.create_draft / read_batch / confirm_draft / discard_draft` | ADR-0002 |
| what became of every row of a file | `read_batch(...).report`, an `UploadReport` | stored with the Batch at the upload, lists capped once; None for older Batches |
| the rows one upload added or updated | `upload_service.read_batch_transactions` | the newest first: the Balance Chain backwards |
| the Transactions an upload's file repeats | `upload_service.read_known_transactions` | by the ids its report keeps; read as they are now, in the same order |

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
- **A check that another request can undo runs under the Account's lock.**
  Closing, deleting, uploading, confirming and discarding take it first
  (`owned_account(..., for_update=True)`, or `owned_batch(..., for_update=True)`
  when only the Batch is known) and read the state after it. Filing a
  Transaction or adding a transfer to a Reimbursement does too
  (`owned_transaction(..., for_update=True)`, `lock_accounts_of`): an Alias
  write may be changing its type.
- **Adding an Account, or changing which Aliases exist, locks them all**
  (`ownership.lock_accounts`), before anything else. One order of locks
  everywhere, or two writes deadlock: the User, the Accounts by id, the
  Reimbursement.
- **Pure modules stay pure.** `balance_calculator`, `settlement`,
  `statistics_calculator`, `statistics_periods`, `statistics_comparison`,
  `statistics_spread`, `internal_transfers`,
  `statement_reader` and `institution_parser` take no session and import no
  web framework (`make architecture`), so their rules are tested without a
  database — keep new arithmetic and statement rules on that side.
- **A refusal is `raise TypedError(context)`**, with no log line beside it;
  lifecycle logs (`*.started`, `*.done`, counters, `duration_ms`) stay. Read
  `docs/logging_and_errors.md` before writing any log or error.
- Domain words come from `GLOSSARY.md`, and ADRs in `docs/adr/` record
  decisions not to re-open in passing.
