"""add aliases to accounts

Revision ID: 90e6a1cfa47a
Revises: 098d8f475e7b
Create Date: 2026-12-13 15:43:22.763372

The names other statements use for an Account (ADR-0004). Existing accounts
get none, which is today's behaviour: a transfer is internal only when it
names another account's institution name. The empty-array server default
stays after the upgrade, so an INSERT that omits the column keeps working.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "90e6a1cfa47a"
down_revision: str | Sequence[str] | None = "098d8f475e7b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "accounts",
        sa.Column(
            "aliases",
            postgresql.ARRAY(sa.String(length=100)),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema. Drops every alias the owner has set."""
    op.drop_column("accounts", "aliases")
