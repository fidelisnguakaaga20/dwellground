"""Establish the migration baseline without creating product tables.

Revision ID: 0001_foundation
Revises: None
"""

revision: str = "0001_foundation"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Alembic records the baseline in its own version table.
    pass


def downgrade() -> None:
    # No product schema exists in this batch.
    pass
