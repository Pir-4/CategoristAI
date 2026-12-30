"""add category groups

Revision ID: 6c6686cf8c31
Revises: a4b77bcc8aa7
Create Date: 2026-12-30 17:27:55.346314

Headings the owner puts their Categories under. Categories that already exist
are in none: nobody could say so before. A downgrade drops the groups and
which Category was in which; the Categories stay.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "6c6686cf8c31"
down_revision: str | Sequence[str] | None = "a4b77bcc8aa7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "category_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=30), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_category_groups_user_id_users"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_category_groups"),
    )
    op.create_index(
        "uq_category_groups_user_id_lower_name",
        "category_groups",
        ["user_id", sa.text("lower(name)")],
        unique=True,
    )
    op.add_column("categories", sa.Column("group_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_categories_group_id_category_groups",
        "categories",
        "category_groups",
        ["group_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "fk_categories_group_id_category_groups",
        "categories",
        type_="foreignkey",
    )
    op.drop_column("categories", "group_id")
    op.drop_index(
        "uq_category_groups_user_id_lower_name", table_name="category_groups"
    )
    op.drop_table("category_groups")
