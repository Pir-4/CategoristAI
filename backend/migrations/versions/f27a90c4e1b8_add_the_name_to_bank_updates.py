"""add merchant and occurrence to bank_updates

Revision ID: f27a90c4e1b8
Revises: e81f4c2d9b36
Create Date: 2026-12-30 21:00:00.000000

A later statement may have a payment under another name. The updates kept so
far were all found by the name the Transaction has, so they take it from there.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f27a90c4e1b8"
down_revision: str | Sequence[str] | None = "e81f4c2d9b36"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "bank_updates", sa.Column("merchant", sa.String(150), nullable=True)
    )
    op.add_column(
        "bank_updates", sa.Column("occurrence", sa.Integer(), nullable=True)
    )
    op.execute(
        "UPDATE bank_updates SET merchant = transactions.merchant, "
        "occurrence = transactions.occurrence FROM transactions "
        "WHERE transactions.id = bank_updates.transaction_id"
    )
    op.alter_column("bank_updates", "merchant", nullable=False)
    op.alter_column("bank_updates", "occurrence", nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("bank_updates", "occurrence")
    op.drop_column("bank_updates", "merchant")
