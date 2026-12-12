"""add bank state, reported balance, upload batches and reconciliations

Revision ID: 68d27cd4c682
Revises: 34f1173cb0c8
Create Date: 2026-10-04 13:55:11.046264

Additive only, on purpose. The rename of the ``pending`` pipeline status
follows in a separate revision, so a half-applied deploy never leaves the
status column holding a value the application does not know.

"""

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "68d27cd4c682"
down_revision: str | Sequence[str] | None = "34f1173cb0c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "upload_batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "uq_upload_batches_one_draft_per_account",
        "upload_batches",
        ["account_id"],
        unique=True,
        postgresql_where=sa.text("status = 'draft'"),
    )
    op.create_table(
        "reconciliations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("batch_id", sa.Uuid(), nullable=False),
        sa.Column(
            "computed_booked", sa.Numeric(precision=12, scale=2), nullable=False
        ),
        sa.Column(
            "reported_booked", sa.Numeric(precision=12, scale=2), nullable=True
        ),
        sa.Column(
            "computed_available",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column(
            "reported_available",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column(
            "booked_difference",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
        sa.Column(
            "available_difference",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column("reconciled_through", sa.DateTime(), nullable=True),
        sa.Column(
            "confirmed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["batch_id"], ["upload_batches.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("batch_id"),
    )

    # --- accounts.currency / accounts.product ---------------------------
    # Added nullable, backfilled explicitly, then made NOT NULL. Defaulting
    # them in application code instead would hide which value a pre-existing
    # account actually got.
    op.add_column(
        "accounts", sa.Column("currency", sa.String(length=3), nullable=True)
    )
    op.add_column(
        "accounts", sa.Column("product", sa.String(length=30), nullable=True)
    )
    # Every account that exists is a Revolut GBP account. The product is read
    # from the name the institution uses for it, which is the only evidence
    # the row carries - a savings vault is labelled as one.
    op.execute(
        """
        UPDATE accounts
        SET currency = 'GBP',
            product  = CASE
                WHEN institution_acc_name ILIKE '%saving%' THEN 'Savings'
                ELSE 'Current'
            END
        WHERE currency IS NULL OR product IS NULL
        """
    )
    op.alter_column("accounts", "currency", nullable=False)
    op.alter_column("accounts", "product", nullable=False)

    # --- transactions ---------------------------------------------------
    op.add_column(
        "transactions", sa.Column("batch_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "transactions",
        sa.Column(
            "reported_balance", sa.Numeric(precision=12, scale=2), nullable=True
        ),
    )
    op.add_column(
        "transactions",
        sa.Column("bank_state", sa.String(length=20), nullable=True),
    )
    # The bank's own State was already archived in raw_data, so rows imported
    # before this column existed can be given their real state rather than a
    # blanket "settled". That matters: the six reverted rows on live data are
    # exactly the 132.93 the old importer counted as real money, and this is
    # what takes them out of the balance without a re-import.
    op.execute(
        """
        UPDATE transactions
        SET bank_state = CASE raw_data ->> 'State'
            WHEN 'REVERTED' THEN 'reverted'
            WHEN 'PENDING'  THEN 'pending'
            ELSE 'settled'
        END
        WHERE bank_state IS NULL
        """
    )
    op.alter_column("transactions", "bank_state", nullable=False)
    # reported_balance is deliberately left NULL for pre-existing rows. The
    # statement's Balance column is text in raw_data and formatted per
    # product ("£2,100.00" in one export, "100.00" in another); absent is
    # what the column already means for a row the bank gave no figure for,
    # and these rows are re-imported anyway once the product filter changes
    # their occurrence numbering.

    op.create_foreign_key(
        "transactions_batch_id_fkey",
        "transactions",
        "upload_batches",
        ["batch_id"],
        ["id"],
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        "transactions_batch_id_fkey", "transactions", type_="foreignkey"
    )
    op.drop_column("transactions", "bank_state")
    op.drop_column("transactions", "reported_balance")
    op.drop_column("transactions", "batch_id")
    op.drop_column("accounts", "product")
    op.drop_column("accounts", "currency")
    op.drop_table("reconciliations")
    op.drop_index(
        "uq_upload_batches_one_draft_per_account",
        table_name="upload_batches",
        postgresql_where=sa.text("status = 'draft'"),
    )
    op.drop_table("upload_batches")
