"""rename the pending pipeline status to uncategorized

Revision ID: 7a1c0b4e2f53
Revises: 68d27cd4c682
Create Date: 2026-10-04 14:05:00.000000

Deliberately a separate revision, applied *after* ``bank_state`` exists. Run
the other way round, a half-applied deploy would leave the status column
holding ``uncategorized`` while the running application still only knows
``pending`` - and with no bank_state column to say what the money did.

The column is a plain String, not a Postgres enum, so this is a data update
and nothing locks.

"""

from collections.abc import Sequence

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "7a1c0b4e2f53"
down_revision: str | Sequence[str] | None = "68d27cd4c682"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute(
        """
        UPDATE transactions
        SET status = 'uncategorized'
        WHERE status = 'pending'
        """
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute(
        """
        UPDATE transactions
        SET status = 'pending'
        WHERE status = 'uncategorized'
        """
    )
