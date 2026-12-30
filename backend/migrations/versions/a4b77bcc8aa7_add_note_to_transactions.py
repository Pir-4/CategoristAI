"""add note to transactions

Revision ID: a4b77bcc8aa7
Revises: f5b108c17697
Create Date: 2026-12-30 17:03:56.456509

The owner's own words on a Transaction. Rows that already exist have none:
nobody could write one before. A downgrade drops what was written.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4b77bcc8aa7"
down_revision: str | Sequence[str] | None = "f5b108c17697"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "transactions", sa.Column("note", sa.String(length=200), nullable=True)
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("transactions", "note")
