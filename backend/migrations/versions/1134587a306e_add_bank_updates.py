"""add bank updates

Revision ID: 1134587a306e
Revises: 6f39a61036e2
Create Date: 2026-12-29 19:31:20.462846

What a later statement says became of a pending payment, held beside the
Draft until it is confirmed. No backfill: a payment already stored as pending
is updated by the next statement that names it. A downgrade drops the updates
of open Drafts and the record of the applied ones; the Transactions keep what
was applied to them.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1134587a306e"
down_revision: str | Sequence[str] | None = "6f39a61036e2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "bank_updates",
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column("transaction_id", sa.Uuid(), nullable=False),
        sa.Column("statement_position", sa.Integer(), nullable=True),
        sa.Column("bank_state", sa.String(length=20), nullable=False),
        sa.Column("completed_date", sa.DateTime(), nullable=False),
        sa.Column(
            "reported_balance",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
        sa.Column("raw_data", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["batch_id"],
            ["upload_batches.id"],
            name="fk_bank_updates_batch_id_upload_batches",
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"],
            ["transactions.id"],
            name="fk_bank_updates_transaction_id_transactions",
        ),
        sa.PrimaryKeyConstraint(
            "batch_id", "transaction_id", name="pk_bank_updates"
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("bank_updates")
