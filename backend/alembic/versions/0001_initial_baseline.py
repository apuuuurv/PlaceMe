"""Initial baseline migration

Revision ID: 0001_initial_baseline
Revises:
Create Date: 2026-12-05 18:55:00

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0001_initial_baseline"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Initial empty baseline establishing alembic_version tracking."""
    pass


def downgrade() -> None:
    """Revert baseline."""
    pass
