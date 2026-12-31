"""Domain exceptions.

Three planes, kept apart on purpose:

* ``UploadError``   - file level. Nothing can be imported, abort the request.
* ``RowError``      - row level. Collected, never aborts the import.
* ``AuthError``     - the caller is not who they claim to be. Aborts with 401.
* ``InvariantError`` - "this cannot happen". A bug, fail loud with a 500.

Every class carries a stable ``code`` so two errors with similar wording are
still distinguishable in logs and in the API response.
"""

from typing import Any

from .constants import ErrorCode


class AppError(Exception):
    """Root of every error CategoristAI raises deliberately."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    message: str = "Unexpected application error"

    def __init__(self, message: str | None = None, **context: Any):
        self.message = message or type(self).message
        self.context = context
        super().__init__(self.message)

    def __str__(self) -> str:
        base = f"[{self.code}] {self.message}"
        if not self.context:
            return base
        details = ", ".join(f"{k}={v!r}" for k, v in self.context.items())
        return f"{base} ({details})"

    def log_fields(self) -> dict[str, Any]:
        """Structured fields for structlog - never a pre-formatted string."""
        return {"error_code": str(self.code), **self.context}


class UploadError(AppError):
    """File level: the upload cannot proceed at all."""

    http_status = 422


class RowError(AppError):
    """Row level: this row is bad, the rest of the file is still fine."""

    http_status = 422

    def log_fields(self) -> dict[str, Any]:
        """Without the row's `description`: it is often a person's name. The
        context keeps it, as the report shows the row to its owner."""
        fields = super().log_fields()
        fields.pop("description", None)
        return fields


class AuthError(AppError):
    """Request level: authentication failed. Nothing else can proceed.

    ``context`` is echoed to the client in ``details``, so nothing that would
    let a caller distinguish "no such login" from "wrong password" may be put
    there. The specific reason belongs in the log line, which is ours.
    """

    http_status = 401


class InvariantError(AppError):
    """A guarantee the code makes was violated. This is a bug."""

    code = ErrorCode.INTERNAL_ERROR
    http_status = 500


# --------------------------------------------------------------------------
# File level
# --------------------------------------------------------------------------


class UnsupportedInstitutionError(UploadError):
    code = ErrorCode.UNSUPPORTED_INSTITUTION
    message = "No CSV parser is available for this institution"


class EmptyCsvFileError(UploadError):
    code = ErrorCode.EMPTY_CSV_FILE
    http_status = 400
    message = "The uploaded file is empty or has no data rows"


class CsvDecodeError(UploadError):
    code = ErrorCode.CSV_DECODE_FAILED
    http_status = 400
    message = "The uploaded file is not valid UTF-8 text"


class UnknownCsvFormatError(UploadError):
    code = ErrorCode.CSV_FORMAT_UNKNOWN
    message = "CSV header does not match any known export format"


class DuplicateHeadersError(UploadError):
    code = ErrorCode.CSV_DUPLICATE_HEADERS
    message = "CSV header contains duplicate column names"


class FileTooLargeError(UploadError):
    code = ErrorCode.FILE_TOO_LARGE
    http_status = 413
    message = "The uploaded file is too large"


class StatementCurrencyMismatchError(UploadError):
    """The statement is denominated in a currency the Account does not hold.

    File level, not row level: an Account has exactly one currency, so a
    single foreign row means the file belongs to a different Account. Taking
    the rest of it would build a balance chain out of two currencies.
    """

    code = ErrorCode.STATEMENT_CURRENCY_MISMATCH
    message = "The statement's currency does not match this account's"


class StatementProductMismatchError(UploadError):
    """The file's layout never holds rows of the Account's Product.

    File level, and settled before any row is read: a vault's export has no
    Product column, so nothing in its rows would stop them from being
    imported into a current account.

    Builds its own message, because the Product the file is for is what the
    user needs in order to pick the right Account.
    """

    code = ErrorCode.STATEMENT_PRODUCT_MISMATCH
    message = "This statement is for an account of another product"

    def __init__(self, *, statement_products: list[str], account_product: str):
        super().__init__(
            f"This statement is for a {' or '.join(statement_products)} "
            f"account, and this account is {account_product}",
            statement_products=statement_products,
            account_product=account_product,
        )


# --------------------------------------------------------------------------
# Row level
# --------------------------------------------------------------------------


class RowValidationError(RowError):
    code = ErrorCode.ROW_VALIDATION_FAILED
    message = "Row does not match the expected format"


class MissingColumnError(RowError):
    code = ErrorCode.ROW_MISSING_COLUMN
    message = "Required column is missing from this row"


class UnknownRowStateError(RowError):
    code = ErrorCode.ROW_UNKNOWN_STATE
    message = "Unrecognised transaction state"


class UnknownTransactionTypeError(RowError):
    code = ErrorCode.ROW_UNKNOWN_TRANSACTION_TYPE
    message = "This kind of transaction is not known"


class UnknownSavingOperationError(RowError):
    code = ErrorCode.ROW_UNKNOWN_SAVING_OPERATION
    message = "Unknown savings operation in the Description column"


class SavingAmountMissingError(RowError):
    code = ErrorCode.ROW_SAVING_AMOUNT_MISSING
    message = "This row has no amount in Money in or Money out"


class DescriptionRuleMissingError(RowError):
    code = ErrorCode.ROW_DESCRIPTION_RULE_MISSING
    message = "Cannot read the description of this kind of transaction"


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------


class TransactionPersistError(AppError):
    code = ErrorCode.TRANSACTION_PERSIST_FAILED
    http_status = 500
    message = "Failed to save transactions"


class DuplicateIdentityInBatchError(InvariantError):
    code = ErrorCode.DUPLICATE_IDENTITY_IN_BATCH
    message = "Two rows in one batch resolve to the same transaction identity"


# --------------------------------------------------------------------------
# Authentication / authorisation
# --------------------------------------------------------------------------


class InvalidCredentialsError(AuthError):
    """Deliberately says nothing about *which* half was wrong.

    Raise it with no context: an "unknown login" hint here would turn the
    login endpoint into a user-enumeration oracle. The log line at the call
    site carries the real reason.
    """

    code = ErrorCode.INVALID_CREDENTIALS
    message = "Login or password is incorrect"


class InvalidTokenError(AuthError):
    code = ErrorCode.INVALID_TOKEN
    message = "Could not validate credentials"


class TokenExpiredError(AuthError):
    code = ErrorCode.TOKEN_EXPIRED
    message = "Token has expired"


class InvalidRefreshTokenError(AuthError):
    code = ErrorCode.REFRESH_TOKEN_INVALID
    message = "Refresh token is unknown or has already been used"


class PermissionDeniedError(AppError):
    code = ErrorCode.PERMISSION_DENIED
    http_status = 403
    message = "You do not have permission to perform this action"


# --------------------------------------------------------------------------
# Accounts
# --------------------------------------------------------------------------


class AccountNotFoundError(AppError):
    """No such account *for this user*.

    Raised for an account owned by somebody else as well: telling the caller
    "exists, but not yours" would let them enumerate other users' accounts.
    """

    code = ErrorCode.ACCOUNT_NOT_FOUND
    http_status = 404
    message = "Account not found"


class UnknownAccountProductError(AppError):
    """The product is not one this institution exports.

    Refused at creation rather than discovered later: the importer filters
    every uploaded row against this value, so a word the institution never
    writes would not fail - it would quietly match nothing.
    """

    code = ErrorCode.ACCOUNT_PRODUCT_UNKNOWN
    http_status = 422
    message = "This institution does not have a product by that name"


class AccountClosedError(AppError):
    """An upload to an Account its owner has closed.

    409: reopening the Account makes the same request acceptable.
    """

    code = ErrorCode.ACCOUNT_CLOSED
    http_status = 409
    message = "This account is closed. Reopen it before uploading a statement."


class AccountHasOpenDraftError(AppError):
    """Closing an Account whose last upload is still a Draft.

    The Draft would be stranded on an Account the owner no longer looks at.
    The context names the Batch to go and deal with.
    """

    code = ErrorCode.ACCOUNT_HAS_OPEN_DRAFT
    http_status = 409
    message = (
        "This account has an open draft. "
        "Confirm or discard it before closing the account."
    )


class AccountHasUploadsError(AppError):
    """Deleting an Account a statement was uploaded to.

    Deletion undoes an Account created by mistake; one with an Upload Batch,
    draft or confirmed, holds history, and is closed instead.
    """

    code = ErrorCode.ACCOUNT_HAS_UPLOADS
    http_status = 409
    message = (
        "This account has uploaded statements, so it cannot be deleted. "
        "A closed account keeps its history."
    )


class IncompleteOpeningBalanceError(AppError):
    """An opening figure without its date, or a date without its figure.

    Both or neither: a figure with no date has nothing to anchor it to, and a
    date with no figure anchors nothing. Defaulting either half would invent
    an Opening Balance the user never stated.
    """

    code = ErrorCode.OPENING_BALANCE_INCOMPLETE
    http_status = 422
    message = (
        "An opening balance needs both an amount and the date it applies from"
    )


class AliasTransferCategorisedError(AppError):
    """A change of Aliases would make internal a transfer that carries a
    Category, which an Internal Transfer never does.

    Refused whole rather than cleared, so filing is never erased silently
    (ADR-0004, amendment). 409: the owner's agreement to clear those
    Categories, sent with the request, makes it acceptable. An agreement to
    an outdated preview is refused like none. The context names the transfers
    by id, the first ones when there are many, and counts them all.
    """

    code = ErrorCode.ALIAS_TRANSFER_CATEGORISED
    http_status = 409
    message = (
        "With this change some transfers that have a category would become "
        "internal, which have none. It cannot be saved unless you agree to "
        "clear those categories"
    )


class AliasTransferInReimbursementError(AppError):
    """A change of Aliases would make internal a transfer that belongs to a
    Reimbursement, which holds external ones only (ADR-0005).

    409: taking the transfer out of its Reimbursement makes the same request
    acceptable. The context is that of `AliasTransferCategorisedError`.
    """

    code = ErrorCode.ALIAS_TRANSFER_IN_REIMBURSEMENT
    http_status = 409
    message = (
        "With this change some transfers that belong to a reimbursement would "
        "become internal. It cannot be saved while they belong to it"
    )


# --------------------------------------------------------------------------
# Balances
# --------------------------------------------------------------------------


class BalanceCurrencyMismatchError(AppError):
    """Refused rather than converted. Conversion is a later phase."""

    code = ErrorCode.BALANCE_CURRENCY_MISMATCH
    http_status = 422
    message = "Accounts held in different currencies cannot be totalled"


# --------------------------------------------------------------------------
# Upload batches
# --------------------------------------------------------------------------


class BatchNotFoundError(AppError):
    """No such batch under any account this user owns. See AccountNotFound."""

    code = ErrorCode.BATCH_NOT_FOUND
    http_status = 404
    message = "Upload batch not found"


class DraftAlreadyOpenError(AppError):
    """A second upload while a Draft is open.

    Refused so that "the balance after this import" stays one number: two
    open drafts on one account would make the figure the user compares
    against their banking app ambiguous.
    """

    code = ErrorCode.DRAFT_ALREADY_OPEN
    http_status = 409
    message = (
        "This account already has an open draft. "
        "Confirm or discard it before uploading again."
    )


class BatchAlreadyConfirmedError(AppError):
    """Confirming or discarding a batch that is already history.

    Reconciliations are immutable, and a confirmed batch's rows are the
    account's history - neither can be re-decided.
    """

    code = ErrorCode.BATCH_ALREADY_CONFIRMED
    http_status = 409
    message = "This upload batch has already been confirmed"


class MissingPaymentNotFoundError(AppError):
    """The Draft asks nothing about this Transaction: its file has it, or
    does not cover it, or it is not this user's."""

    code = ErrorCode.MISSING_PAYMENT_NOT_FOUND
    http_status = 404
    message = "The statement does not ask about this payment"


class SamePaymentNotFoundError(AppError):
    """The Transaction a missing payment is said to be is not one of those
    offered. 422, as a reference in the body that cannot be used."""

    code = ErrorCode.SAME_PAYMENT_NOT_FOUND
    http_status = 422
    message = "This transaction cannot be the same payment"


# --------------------------------------------------------------------------
# Transactions
# --------------------------------------------------------------------------


class TransactionNotFoundError(AppError):
    """No such transaction under any account this user owns. See above."""

    code = ErrorCode.TRANSACTION_NOT_FOUND
    http_status = 404
    message = "Transaction not found"


class TransactionCategoryNotFoundError(AppError):
    """The update points at a category that does not exist."""

    code = ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND
    http_status = 422
    message = "The requested category does not exist"


class TransactionTypeNotCategorisableError(AppError):
    """A Category sent for a type outside CATEGORISABLE_TYPES.

    422, not 409: nothing about the Transaction's state could change to make
    it acceptable - its type decides. The context names the type.
    """

    code = ErrorCode.TRANSACTION_TYPE_NOT_CATEGORISABLE
    http_status = 422
    message = (
        "This kind of transaction cannot be filed under a category: "
        "internal transfers, opening balances and interest never are"
    )


class TransactionInReimbursementError(AppError):
    """A Category sent for a transfer that belongs to a Reimbursement.

    Its purchases carry the Categories; filing the transfer too would count
    the same money twice (ADR-0005). 409: removing the transfer from the
    Reimbursement, or dissolving it, makes the request acceptable. The
    context names the Reimbursement.
    """

    code = ErrorCode.TRANSACTION_IN_REIMBURSEMENT
    http_status = 409
    message = (
        "This transfer belongs to a reimbursement: its purchases carry the "
        "categories. Remove it from the reimbursement to file it directly"
    )


class SpreadWithoutCategoryError(AppError):
    """A Transaction without a Category was said to cover several months.

    Statistics spread what a Category holds, so there is nothing to spread.
    409: filing the Transaction, in the same request too, makes it
    acceptable. The context names the Transaction.
    """

    code = ErrorCode.SPREAD_WITHOUT_CATEGORY
    http_status = 409
    message = (
        "Choose a category first: only a transaction that has one can cover "
        "several months"
    )


class DuplicateTransactionError(AppError):
    """The edited transaction collides with one already stored.

    Same ``ErrorCode`` as the per-row duplicate reported by an upload: from
    the client's side it is the same fact - this transaction already exists.
    """

    code = ErrorCode.DUPLICATE_TRANSACTION
    http_status = 409
    message = "A transaction with these details already exists"


# --------------------------------------------------------------------------
# Categories
# --------------------------------------------------------------------------


class CategoryNotFoundError(AppError):
    """No such category for this user. See AccountNotFound."""

    code = ErrorCode.CATEGORY_NOT_FOUND
    http_status = 404
    message = "Category not found"


class CategoryNameAlreadyTakenError(AppError):
    """Violates the (user_id, lower(name)) unique index on categories.

    The index spans active and archived Categories alike: archiving hides a
    Category from picking, it does not free its name. It ignores case, and
    the request schema strips surrounding whitespace, so "groceries " is
    taken by "Groceries".
    """

    code = ErrorCode.CATEGORY_NAME_ALREADY_TAKEN
    http_status = 409
    message = "You already have a category with this name"


class CategoryNameTakenByArchivedError(CategoryNameAlreadyTakenError):
    """The name is held by one of the caller's archived Categories.

    Its own code because the remedy differs: the client should offer to
    unarchive the holder rather than ask for another name. The context
    carries `archived_category_id`, the caller's own row, so the client can
    unarchive it without a second lookup. A subclass, so code catching
    "name taken" catches both.
    """

    code = ErrorCode.CATEGORY_NAME_TAKEN_BY_ARCHIVED
    message = "You already have an archived category with this name"


class CategoryArchivedError(AppError):
    """An archived Category was sent to file something new under it.

    Archiving retires a Category from picking; it keeps what is already
    filed there, but takes nothing new. 422, as a reference in the body that
    cannot be used. A fact about the Category rather than about the
    Transaction, so its code is not transaction-specific. The context names
    the Category, so a client can offer to unarchive it.
    """

    code = ErrorCode.CATEGORY_ARCHIVED
    http_status = 422
    message = (
        "This category is archived: unarchive it to file new items under it"
    )


# --------------------------------------------------------------------------
# Reimbursements
# --------------------------------------------------------------------------


class PlaceNotFoundError(AppError):
    """A row is to be put before one that is not in that list: deleted or
    moved away since the client read it, somebody else's, or the row itself.
    422, as a reference in the body that cannot be used."""

    code = ErrorCode.PLACE_NOT_FOUND
    http_status = 422
    message = "The list has changed since you opened it. Try again"


class CategoryGroupNotFoundError(AppError):
    """No such Category Group for this user. See AccountNotFound."""

    code = ErrorCode.CATEGORY_GROUP_NOT_FOUND
    http_status = 404
    message = "Category group not found"


class CategoryGroupNameAlreadyTakenError(AppError):
    """Violates the (user_id, lower(name)) unique index on category_groups.
    It ignores case, and the request schema strips surrounding whitespace."""

    code = ErrorCode.CATEGORY_GROUP_NAME_ALREADY_TAKEN
    http_status = 409
    message = "You already have a category group with this name"


class CategoryGroupReferenceNotFoundError(AppError):
    """The body of a Category names a group that does not exist for this
    user. 422 and a code of its own: the path named a resource that exists,
    so a client can tell a wrong group from a missing Category."""

    code = ErrorCode.CATEGORY_GROUP_REFERENCE_NOT_FOUND
    http_status = 422
    message = "The requested category group does not exist"


class ReimbursementNotFoundError(AppError):
    """No such Reimbursement for this user. See AccountNotFound."""

    code = ErrorCode.REIMBURSEMENT_NOT_FOUND
    http_status = 404
    message = "Reimbursement not found"


class ReimbursedPurchaseNotFoundError(AppError):
    """No such purchase in this Reimbursement of this user's."""

    code = ErrorCode.REIMBURSED_PURCHASE_NOT_FOUND
    http_status = 404
    message = "Purchase not found in this reimbursement"


class ReimbursementTransferNotFoundError(AppError):
    """The body names a transfer that does not exist, or is another user's.

    422, as for a Category in a transaction update: the resource in the path
    is fine, the reference in the body is what cannot be used. Another
    user's Transaction answers exactly like a missing one.
    """

    code = ErrorCode.REIMBURSEMENT_TRANSFER_NOT_FOUND
    http_status = 422
    message = "The requested transfer does not exist"


class ReimbursementTransferWrongKindError(AppError):
    """Only an outgoing external transfer pays someone back.

    Raised when a transfer joins a group, and when a grouped transfer's
    amount is edited to zero or incoming. 422, not 409: nothing about the
    Transaction's state could change to make it acceptable. The context
    names its type and whether it is (or would be) outgoing.
    """

    code = ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND
    http_status = 422
    message = "Only an outgoing external transfer can belong to a reimbursement"


class ReimbursementTransferNotConfirmedError(AppError):
    """The transfer is in a Draft. Discarding the Draft would pull it out
    from under the Reimbursement, so it may join once confirmed."""

    code = ErrorCode.REIMBURSEMENT_TRANSFER_NOT_CONFIRMED
    http_status = 409
    message = "Confirm the upload this transfer is in before grouping it"


class ReimbursementTransferRevertedError(AppError):
    """A reverted transfer never moved money, so it paid for nothing."""

    code = ErrorCode.REIMBURSEMENT_TRANSFER_REVERTED
    http_status = 409
    message = "A reverted transfer moved no money and cannot pay for purchases"


class ReimbursementTransferAlreadyGroupedError(AppError):
    """One payment is never counted twice. The context names the
    Reimbursement that holds it, the caller's own."""

    code = ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_GROUPED
    http_status = 409
    message = "This transfer already belongs to a reimbursement"


class ReimbursementTransferAlreadyFiledError(AppError):
    """The transfer carries a Category. Refused rather than cleared, so the
    owner's earlier filing is never wiped silently (ADR-0005)."""

    code = ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_FILED
    http_status = 409
    message = (
        "This transfer is filed under a category: clear it before grouping it"
    )


class ReimbursementCurrencyMismatchError(AppError):
    """All transfers of a Reimbursement are in one currency, and its
    purchases in that one too; totals are never added across currencies."""

    code = ErrorCode.REIMBURSEMENT_CURRENCY_MISMATCH
    http_status = 409
    message = "This transfer is in another currency than the others"


class ReimbursementPurchasesExceedTransfersError(AppError):
    """The change would make the purchases add up to more than the
    transfers, claiming money that was never paid back.

    Raised by every write that can move the totals. The context carries both
    totals as the change would leave them, so the owner sees by how much.
    """

    code = ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS
    http_status = 409
    message = "The purchases would add up to more than the transfers"


class ReimbursementLastTransferError(AppError):
    """A Reimbursement never exists without a payment behind it."""

    code = ErrorCode.REIMBURSEMENT_LAST_TRANSFER
    http_status = 409
    message = "This is the only transfer of the split: undo the split instead"


# --------------------------------------------------------------------------
# Users
# --------------------------------------------------------------------------


class UserNotFoundError(AppError):
    code = ErrorCode.USER_NOT_FOUND
    http_status = 404
    message = "User not found"


class LoginAlreadyTakenError(AppError):
    code = ErrorCode.LOGIN_ALREADY_TAKEN
    http_status = 409
    message = "This login is already taken"


class UnexpectedUpdateFieldError(InvariantError):
    """A field exists on the update schema that the service cannot apply."""

    message = "User update payload has a field with no handler"
