"""add the months a payment covers to transactions

Revision ID: b3e8d1f64a07
Revises: a93d5b7e2c14
Create Date: 2026-12-31 14:00:00.000000

How many months the owner says a payment covers, and the first of them. Rows
that already exist cover none: nobody could say so before. A downgrade drops
what was said.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b3e8d1f64a07"
down_revision: str | Sequence[str] | None = "a93d5b7e2c14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "transactions", sa.Column("spread_months", sa.Integer(), nullable=True)
    )
    op.add_column(
        "transactions",
        sa.Column("spread_first_month", sa.Date(), nullable=True),
    )
    op.create_check_constraint(
        "ck_transactions_spread_whole",
        "transactions",
        "(spread_months IS NULL) = (spread_first_month IS NULL)",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "ck_transactions_spread_whole", "transactions", type_="check"
    )
    op.drop_column("transactions", "spread_first_month")
    op.drop_column("transactions", "spread_months")
