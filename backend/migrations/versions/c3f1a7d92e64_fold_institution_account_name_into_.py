"""fold the institution account name into aliases

Revision ID: c3f1a7d92e64
Revises: 48f823574b0a
Create Date: 2026-12-28 12:00:00.000000

An Account is recognised by its Aliases alone, and its name is the owner's
own label, which may repeat (owner's decision, 2026-12-28).

Existing rows: a non-blank `institution_acc_name` is appended to the
Account's aliases, trimmed as the API trims one, unless it is already there.
The importer matched both the same way, so what is recognised stays the same.
A blank one is dropped: it matched every description, which was the bug. A
name shorter than the three characters the API now asks for is still moved;
the owner is told to lengthen it the next time they edit the aliases.

The downgrade restores the column and the unique constraint on
(user_id, name). It FAILS IF DUPLICATE NAMES EXIST BY THEN; DDL being
transactional, nothing changes: rename one and downgrade again. Which alias
came from the column is not recorded, so the first alias is copied back and
the aliases are left alone. An Account without any gets its own id instead:
the old column is required, and a blank would again match every transfer. The
upgrade recognises that placeholder and does not turn it into an alias.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3f1a7d92e64"
down_revision: str | Sequence[str] | None = "48f823574b0a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        r"""
        UPDATE accounts
        SET aliases = aliases || trimmed.name::varchar(100)
        FROM (
            SELECT id,
                   regexp_replace(
                       institution_acc_name, '^\s+|\s+$', '', 'g'
                   ) AS name
            FROM accounts
        ) AS trimmed
        WHERE trimmed.id = accounts.id
          AND trimmed.name <> ''
          AND trimmed.name <> accounts.id::text
          AND trimmed.name <> ALL (accounts.aliases)
        """
    )
    op.drop_column("accounts", "institution_acc_name")
    op.drop_constraint("accounts_user_id_name_key", "accounts", type_="unique")


def downgrade() -> None:
    """Downgrade schema. Fails if a user has two accounts of one name."""
    op.create_unique_constraint(
        "accounts_user_id_name_key", "accounts", ["user_id", "name"]
    )
    op.add_column(
        "accounts",
        sa.Column("institution_acc_name", sa.String(length=100), nullable=True),
    )
    op.execute(
        """
        UPDATE accounts
        SET institution_acc_name = COALESCE(aliases[1], id::text)
        """
    )
    op.alter_column("accounts", "institution_acc_name", nullable=False)
