"""move refunds to their own transaction type

Revision ID: d20ac6c048da
Revises: 90e6a1cfa47a
Create Date: 2026-12-19 11:24:00.000000

A data migration: the schema does not change. `transaction_type` is a plain
String, not a Postgres enum, so the new `refund` value needs no DDL and
nothing locks.

What happens to existing rows. Every row whose bank type, kept in
`raw_data`, is "Card Refund", "Card Chargeback" or "Chargeback Reversal"
becomes `refund`, whatever it was before. Until now the parser classified
them by sign, so a positive one is `income` today and a negative one
`expense`. Amount, merchant and every other column stay as they are: the
merchant is part of the Transaction's identity, and the parser keeps it
unchanged for a refund, so a re-upload after this still finds every row as
a duplicate. The Balance is untouched: the calculator never reads the type.

The bank type is read from `raw_data`, not from the current type, because
the current type is the very thing that was wrong: `income` cannot tell a
refund from a salary.

The downgrade puts each `refund` back by sign, exactly as the parser did
before: positive is `income`, anything else `expense`. The old parser
refused a zero amount for these types, so a zero `refund` can only come from
a later upload; it goes to `expense`, which the old code can read and which
moves no money either way.

Not covered by an automated test: CI upgrades an empty database, so this
would run on nothing. It was verified by hand on the development database
(counts by bank type before and after, upgrade -> downgrade -> upgrade).
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d20ac6c048da"
down_revision: str | Sequence[str] | None = "90e6a1cfa47a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Move refunds, chargebacks and chargeback reversals to `refund`."""
    op.execute(
        """
        UPDATE transactions
        SET transaction_type = 'refund'
        WHERE raw_data ->> 'Type' IN (
            'Card Refund', 'Card Chargeback', 'Chargeback Reversal'
        )
        """
    )


def downgrade() -> None:
    """Put every `refund` back to `income` or `expense` by its sign."""
    op.execute(
        """
        UPDATE transactions
        SET transaction_type = CASE
            WHEN amount > 0 THEN 'income'
            ELSE 'expense'
        END
        WHERE transaction_type = 'refund'
        """
    )
