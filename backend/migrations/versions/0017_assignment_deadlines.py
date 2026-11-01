"""Explicit preliminary duty deadlines; legacy unknown values remain non-actionable.

Revision ID: 0017_assignment_deadlines
Revises: 0016_verification_assignments
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_assignment_deadlines"
down_revision: str | Sequence[str] | None = "0016_verification_assignments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table in ("verification_assignments", "verification_assignment_events"):
        op.add_column(table, sa.Column("due_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in ("verification_assignment_events", "verification_assignments"):
        op.drop_column(table, "due_at")
