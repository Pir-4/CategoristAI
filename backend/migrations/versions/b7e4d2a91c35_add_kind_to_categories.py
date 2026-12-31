"""add kind to categories

Revision ID: b7e4d2a91c35
Revises: a93d5b7e2c14
Create Date: 2026-12-31 12:00:00.000000

Whether the money in a Category is spending, income or savings (ADR-0008).
Categories that already exist become spending, by the server default: the
owner says which are not. A downgrade drops what they said; the Categories
and everything filed under them stay.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7e4d2a91c35"
down_revision: str | Sequence[str] | None = "a93d5b7e2c14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "categories",
        sa.Column(
            "kind",
            sa.String(length=20),
            server_default="spending",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("categories", "kind")
