from enum import StrEnum, auto

# The whole API lives under one prefix so a same-origin single-page app owns
# every other path (`/accounts` the page never collides with the endpoint).
# `app.main` mounts the API here; the refresh cookie's `Path` is built from it.
API_V1 = "/api/v1"


class AppMode(StrEnum):
    DEV = "development"
    PROD = "production"


class LogFormat(StrEnum):
    CONSOLE = auto()
    JSON = auto()


class ErrorCode(StrEnum):
    """Stable machine-readable ids returned to the client and logged."""

    # --- file level: nothing can be imported ---
    UNSUPPORTED_INSTITUTION = auto()
    EMPTY_CSV_FILE = auto()
    CSV_DECODE_FAILED = auto()
    CSV_FORMAT_UNKNOWN = auto()
    CSV_DUPLICATE_HEADERS = auto()
    FILE_TOO_LARGE = auto()
    STATEMENT_CURRENCY_MISMATCH = auto()
    STATEMENT_PRODUCT_MISMATCH = auto()

    # --- row level: one row is bad, import continues ---
    ROW_VALIDATION_FAILED = auto()
    ROW_MISSING_COLUMN = auto()
    ROW_UNKNOWN_STATE = auto()
    ROW_UNKNOWN_TRANSACTION_TYPE = auto()
    ROW_UNKNOWN_SAVING_OPERATION = auto()
    ROW_SAVING_AMOUNT_MISSING = auto()
    ROW_DESCRIPTION_RULE_MISSING = auto()
    ROW_INTERNAL_ERROR = auto()

    # --- persistence ---
    DUPLICATE_TRANSACTION = auto()
    TRANSACTION_PERSIST_FAILED = auto()
    DUPLICATE_IDENTITY_IN_BATCH = auto()

    # --- accounts ---
    ACCOUNT_NOT_FOUND = auto()
    ACCOUNT_PRODUCT_UNKNOWN = auto()
    ACCOUNT_CLOSED = auto()
    ACCOUNT_HAS_OPEN_DRAFT = auto()
    ACCOUNT_HAS_UPLOADS = auto()
    OPENING_BALANCE_INCOMPLETE = auto()
    ALIAS_TRANSFER_CATEGORISED = auto()
    ALIAS_TRANSFER_IN_REIMBURSEMENT = auto()

    # --- balances ---
    BALANCE_CURRENCY_MISMATCH = auto()

    # --- upload batches ---
    BATCH_NOT_FOUND = auto()
    DRAFT_ALREADY_OPEN = auto()
    BATCH_ALREADY_CONFIRMED = auto()
    MISSING_PAYMENT_NOT_FOUND = auto()
    SAME_PAYMENT_NOT_FOUND = auto()

    # --- transactions ---
    TRANSACTION_NOT_FOUND = auto()
    TRANSACTION_CATEGORY_NOT_FOUND = auto()
    TRANSACTION_TYPE_NOT_CATEGORISABLE = auto()
    TRANSACTION_IN_REIMBURSEMENT = auto()
    SPREAD_WITHOUT_CATEGORY = auto()

    # --- categories ---
    CATEGORY_NOT_FOUND = auto()
    CATEGORY_NAME_ALREADY_TAKEN = auto()
    CATEGORY_NAME_TAKEN_BY_ARCHIVED = auto()
    CATEGORY_ARCHIVED = auto()

    # --- the owner's order of accounts, categories and groups ---
    PLACE_NOT_FOUND = auto()

    # --- category groups ---
    CATEGORY_GROUP_NOT_FOUND = auto()
    CATEGORY_GROUP_NAME_ALREADY_TAKEN = auto()
    CATEGORY_GROUP_REFERENCE_NOT_FOUND = auto()

    # --- reimbursements ---
    REIMBURSEMENT_NOT_FOUND = auto()
    REIMBURSED_PURCHASE_NOT_FOUND = auto()
    REIMBURSEMENT_TRANSFER_NOT_FOUND = auto()
    REIMBURSEMENT_TRANSFER_WRONG_KIND = auto()
    REIMBURSEMENT_TRANSFER_NOT_CONFIRMED = auto()
    REIMBURSEMENT_TRANSFER_REVERTED = auto()
    REIMBURSEMENT_TRANSFER_ALREADY_GROUPED = auto()
    REIMBURSEMENT_TRANSFER_ALREADY_FILED = auto()
    REIMBURSEMENT_CURRENCY_MISMATCH = auto()
    REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS = auto()
    REIMBURSEMENT_LAST_TRANSFER = auto()

    # --- authentication / authorisation ---
    INVALID_CREDENTIALS = auto()
    INVALID_TOKEN = auto()
    TOKEN_EXPIRED = auto()
    REFRESH_TOKEN_INVALID = auto()
    PERMISSION_DENIED = auto()

    # --- users ---
    USER_NOT_FOUND = auto()
    LOGIN_ALREADY_TAKEN = auto()

    # --- generic ---
    HTTP_ERROR = auto()
    REQUEST_VALIDATION_FAILED = auto()

    # --- bugs ---
    INTERNAL_ERROR = auto()


class SkipReason(StrEnum):
    """Deliberate, expected reasons to leave a row out of the import.

    Kept separate from ErrorCode on purpose: a skip is not an error, and
    a closed enum makes "I don't know what this is" impossible to express
    as a skip.
    """

    PENDING_REFUND = auto()
    FOREIGN_PRODUCT = auto()


class UserRole(StrEnum):
    ADMIN = "admin"
    USER = "user"


class Institution(StrEnum):
    REVOLUT = auto()


class Currency(StrEnum):
    """Currencies an Account can be held in.

    Upper-case values on purpose: this is the ISO 4217 code, and it is what
    the statement's own Currency column contains, so the comparison on import
    needs no normalisation step that could quietly paper over a real mismatch.
    """

    GBP = "GBP"
    EUR = "EUR"
    USD = "USD"


class BankState(StrEnum):
    """What the money did, according to the bank.

    Independent of `TransactionStatus`, which is our own pipeline: a REVERTED
    transaction can be categorised, and a SETTLED one can be uncategorised.
    """

    SETTLED = auto()
    PENDING = auto()
    REVERTED = auto()


class MissingPaymentAnswer(StrEnum):
    """What the owner says of a pending payment that a statement covering its
    day does not have (GLOSSARY: Missing Payment)."""

    STILL_PENDING = auto()
    CANCELLED = auto()
    SAME_PAYMENT = auto()
    """It is another Transaction: the bank booked it at another amount or
    moment, so it was not recognised."""


class TransactionStatus(StrEnum):
    """Where a transaction stands in *our* pipeline. Says nothing about money.

    `UNCATEGORIZED` was once called `PENDING`, which collided with the bank's
    own meaning of the word. One place, one meaning.
    """

    UNCATEGORIZED = auto()
    CATEGORIZED = auto()
    REVIEWED = auto()


class TransactionType(StrEnum):
    EXPENSE = auto()
    INCOME = auto()
    REFUND = auto()
    """Money a merchant gives back, a chargeback, or the reversal of one
    (GLOSSARY: Refund). Spending undone, not income. The amount keeps the
    bank's sign, so a reversal is negative."""
    INTEREST = auto()
    INTERNAL_TRANSFER = auto()
    EXTERNAL_TRANSFER = auto()
    OPENING_BALANCE = auto()


CATEGORISABLE_TYPES: frozenset[TransactionType] = frozenset(
    {
        TransactionType.EXPENSE,
        TransactionType.INCOME,
        TransactionType.REFUND,
        TransactionType.EXTERNAL_TRANSFER,
    }
)
"""The types that can carry a Category (GLOSSARY: Category): money that
crosses the edge of the tracked Accounts, in either direction.

An Internal Transfer only moves money between the owner's own Accounts, the
Opening Balance is an anchor figure, and interest is kept out of Category
totals; filing any of them would distort every total. The one place this
rule lives: assigning a Category checks `in`, and the uncategorised filter
and the Reimbursement rules read the same set (`.in_()` in SQL)."""


class CategoryKind(StrEnum):
    """What the money in a Category is to its owner (GLOSSARY: Category Kind).

    This, and not the bank's `TransactionType`, decides whether money counts
    as income (ADR-0008).
    """

    SPENDING = auto()
    INCOME = auto()
    SAVINGS = auto()
    """Put aside where no tracked Account holds it, such as at a broker, and
    taken back from there: one Category, both directions."""


class Scale(StrEnum):
    """What one page of Statistics covers. A year is shown by months, a month
    by weeks and a week by days."""

    YEAR = auto()
    MONTH = auto()
    WEEK = auto()


class StatisticsRow(StrEnum):
    """The rows of the Statistics page that have figures. The first three take
    more to name: which Category, which group of which Kind, which Kind."""

    CATEGORY = auto()
    GROUP = auto()
    """The Categories of one Kind in a group, or in none."""

    KIND = auto()
    INTEREST = auto()
    NOT_FILED_IN = auto()
    NOT_FILED_OUT = auto()


class EntryKind(StrEnum):
    """What one piece of the money behind a figure is."""

    TRANSACTION = auto()
    """A Transaction, whole."""

    PURCHASE = auto()
    """A Reimbursed Purchase (GLOSSARY)."""

    REMAINDER = auto()
    """What the transfers of a Reimbursement have not accounted for yet."""

    PART = auto()
    """What falls on the days of the figure of a Spread Payment (GLOSSARY)."""


class ComparedTo(StrEnum):
    """What a month is compared to on the Statistics page."""

    TYPICAL_MONTH = auto()
    PREVIOUS_MONTH = auto()
    """Until there is a Typical Month."""

    NOTHING = auto()


class LeftOutReason(StrEnum):
    """Why a month that is over is not full, so not in the Typical Month."""

    FILED_FROM_LATER = auto()
    """An Account is filed from a day after its first."""

    DATA_ENDS_EARLIER = auto()
    """The statements of an Account do not reach its last day."""

    NOT_FILED = auto()
    """Some of its money has no Category yet."""


class BatchStatus(StrEnum):
    """An Upload Batch is a Draft until it is confirmed."""

    DRAFT = auto()
    CONFIRMED = auto()
