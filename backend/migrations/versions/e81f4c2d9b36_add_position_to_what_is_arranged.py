"""add position to accounts, categories and category groups

Revision ID: e81f4c2d9b36
Revises: c3d95e1f7a20
Create Date: 2026-12-30 20:10:00.000000

The place the owner gives a row in its list. Rows that already exist have
none, and keep the order they were listed in until the owner moves one. A
downgrade drops the order that was set.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e81f4c2d9b36"
down_revision: str | Sequence[str] | None = "c3d95e1f7a20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = ("accounts", "category_groups", "categories")


def upgrade() -> None:
    """Upgrade schema."""
    for table in TABLES:
        op.add_column(table, sa.Column("position", sa.Integer(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    for table in reversed(TABLES):
        op.drop_column(table, "position")
