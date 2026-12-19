"""make category names unique regardless of case

Revision ID: 48f823574b0a
Revises: 8e95df6fb6a2
Create Date: 2026-12-19 20:20:54.513554

"Groceries" and "groceries " are one Category (owner's decision,
2026-12-19). The request schema now strips surrounding whitespace, and the
unique constraint on (user_id, name) becomes a unique index on
(user_id, lower(name)), so the database refuses another casing too.

Existing rows: a name with surrounding whitespace is stored trimmed, its
casing kept, as a new one would be. If two of one user's names are then the
same ignoring case and whitespace, creating the index fails and, DDL being
transactional, nothing changes: rename one and upgrade again.

The downgrade restores the case-sensitive constraint under its old name.
Every name already passes it - unique ignoring case is unique - and trimmed
names stay trimmed: the whitespace held no meaning to restore.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "48f823574b0a"
down_revision: str | Sequence[str] | None = "8e95df6fb6a2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        r"""
        UPDATE categories
        SET name = regexp_replace(name, '^\s+|\s+$', '', 'g')
        WHERE name ~ '^\s|\s$'
        """
    )
    op.drop_constraint(
        "categories_user_id_name_key", "categories", type_="unique"
    )
    op.create_index(
        "uq_categories_user_id_lower_name",
        "categories",
        ["user_id", sa.text("lower(name)")],
        unique=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("uq_categories_user_id_lower_name", table_name="categories")
    op.create_unique_constraint(
        "categories_user_id_name_key", "categories", ["user_id", "name"]
    )
