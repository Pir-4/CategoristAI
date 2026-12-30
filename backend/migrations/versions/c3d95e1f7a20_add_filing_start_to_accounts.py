"""add filing start to accounts

Revision ID: c3d95e1f7a20
Revises: 6c6686cf8c31
Create Date: 2026-12-30 17:45:00.000000

The day the owner files an Account's Transactions from. Accounts that already
exist have none: they are filed from their beginning, as before. A downgrade
drops the days that were set.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d95e1f7a20"
down_revision: str | Sequence[str] | None = "6c6686cf8c31"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "accounts", sa.Column("filing_start", sa.Date(), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("accounts", "filing_start")
