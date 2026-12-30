"""add missing_payments, and pending_merchant to bank_updates

Revision ID: a93d5b7e2c14
Revises: f27a90c4e1b8
Create Date: 2026-12-30 22:00:00.000000

The questions a Draft asks about pending payments its file does not have, and
the name a payment was pending under. The updates kept so far were found by
the name the Transaction has. A downgrade drops the answers of open Drafts.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a93d5b7e2c14"
down_revision: str | Sequence[str] | None = "f27a90c4e1b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "missing_payments",
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("answer", sa.String(20), nullable=False),
        sa.Column("same_as_id", sa.Uuid(), nullable=True),
        sa.CheckConstraint(
            "(answer = 'same_payment') = (same_as_id IS NOT NULL)",
            name="ck_missing_payments_same_as_id",
        ),
        sa.ForeignKeyConstraint(["batch_id"], ["upload_batches.id"]),
        sa.ForeignKeyConstraint(["same_as_id"], ["transactions.id"]),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"]),
        sa.PrimaryKeyConstraint("batch_id", "transaction_id"),
        sa.UniqueConstraint("batch_id", "same_as_id"),
    )
    op.add_column(
        "bank_updates",
        sa.Column("pending_merchant", sa.String(150), nullable=True),
    )
    op.execute("UPDATE bank_updates SET pending_merchant = merchant")
    op.alter_column("bank_updates", "pending_merchant", nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("bank_updates", "pending_merchant")
    op.drop_table("missing_payments")
