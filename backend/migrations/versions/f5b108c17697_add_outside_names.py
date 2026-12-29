"""add outside names

Revision ID: f5b108c17697
Revises: 1134587a306e
Create Date: 2026-12-29 20:05:20.617170

The names the owner said are not their Accounts, so that they are not offered
as Aliases again. Nothing to backfill: nobody could say so before. A downgrade
drops what was said, and every name is offered again.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f5b108c17697"
down_revision: str | Sequence[str] | None = "1134587a306e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "outside_names",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_outside_names_user_id_users"
        ),
        sa.PrimaryKeyConstraint("user_id", "name", name="pk_outside_names"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("outside_names")
