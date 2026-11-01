"""Immutable preliminary corrections; no approval, inferred decisions or evidence access.

Revision ID: 0014_preliminary_triage
Revises: 0013_listing_details
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_preliminary_triage"
down_revision: str | Sequence[str] | None = "0013_listing_details"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "review_change_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("review_version", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("reason_mask", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "review_version > 0", name=op.f("ck_review_change_requests_positive_review_version")
        ),
        sa.CheckConstraint(
            "reason_mask BETWEEN 1 AND 63", name=op.f("ck_review_change_requests_valid_reasons")
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_review_change_requests_valid_digest")
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
            name=op.f("fk_review_change_requests_property_id_review_events"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_review_change_requests_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_change_requests")),
        sa.UniqueConstraint(
            "property_id", "review_version", name=op.f("uq_review_change_requests_property_id")
        ),
    )


def downgrade() -> None:
    op.drop_table("review_change_requests")
