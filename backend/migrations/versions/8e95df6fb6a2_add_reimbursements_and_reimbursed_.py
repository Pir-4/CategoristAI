"""add reimbursements and reimbursed purchases

Revision ID: 8e95df6fb6a2
Revises: d20ac6c048da
Create Date: 2026-12-19 11:56:27.671535

A Reimbursement groups outgoing external transfers with the purchases they
paid for (ADR-0005). Two new tables and a nullable `reimbursement_id` on
transactions, so a Transaction is in at most one Reimbursement by
construction. Existing rows are in none: nothing is rewritten.

The downgrade drops every Reimbursement and purchase the owner has entered,
and the link from their transfers.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8e95df6fb6a2"
down_revision: str | Sequence[str] | None = "d20ac6c048da"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "reimbursements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("note", sa.String(length=200), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name="fk_reimbursements_user_id_users"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_reimbursements"),
    )
    op.create_table(
        "reimbursed_purchases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("reimbursement_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("merchant", sa.String(length=150), nullable=True),
        sa.Column("description", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "amount > 0", name="ck_reimbursed_purchases_amount_positive"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name="fk_reimbursed_purchases_category_id_categories",
        ),
        sa.ForeignKeyConstraint(
            ["reimbursement_id"],
            ["reimbursements.id"],
            name="fk_reimbursed_purchases_reimbursement_id_reimbursements",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_reimbursed_purchases"),
    )
    op.create_index(
        "ix_reimbursed_purchases_reimbursement_id",
        "reimbursed_purchases",
        ["reimbursement_id"],
        unique=False,
    )
    op.add_column(
        "transactions",
        sa.Column("reimbursement_id", sa.Uuid(), nullable=True),
    )
    op.create_index(
        "ix_transactions_reimbursement_id",
        "transactions",
        ["reimbursement_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_transactions_reimbursement_id_reimbursements",
        "transactions",
        "reimbursements",
        ["reimbursement_id"],
        ["id"],
    )


def downgrade() -> None:
    """Downgrade schema. Drops every Reimbursement and purchase."""
    op.drop_constraint(
        "fk_transactions_reimbursement_id_reimbursements",
        "transactions",
        type_="foreignkey",
    )
    op.drop_index("ix_transactions_reimbursement_id", table_name="transactions")
    op.drop_column("transactions", "reimbursement_id")
    op.drop_index(
        "ix_reimbursed_purchases_reimbursement_id",
        table_name="reimbursed_purchases",
    )
    op.drop_table("reimbursed_purchases")
    op.drop_table("reimbursements")
