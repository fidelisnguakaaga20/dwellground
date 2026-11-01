"""Preliminary duties, with no verification outcomes or inferred assignments.

Revision ID: 0016_verification_assignments
Revises: 0015_structured_location
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_verification_assignments"
down_revision: str | Sequence[str] | None = "0015_structured_location"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "verification_assignments",
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("review_version", sa.Integer(), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("assignee_user_id", sa.Uuid(), nullable=False),
        sa.Column("assigned_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "version > 0 AND review_version > 0",
            name=op.f("ck_verification_assignments_positive_versions"),
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_verification_assignments_valid_digest"),
        ),
        sa.CheckConstraint(
            "state IN ('assigned','accepted','declined','cancelled')",
            name=op.f("ck_verification_assignments_valid_state"),
        ),
        sa.CheckConstraint(
            "assigned_by_user_id <> assignee_user_id",
            name=op.f("ck_verification_assignments_separate_assignee"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["listing_reviews.property_id"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignments_property_id_listing_reviews"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignments_property_id_review_events"),
        ),
        sa.ForeignKeyConstraint(
            ["assignee_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignments_assignee_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["assigned_by_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignments_assigned_by_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("property_id", name=op.f("pk_verification_assignments")),
    )
    op.create_index(
        "ix_verification_assignments_assignee_user_id",
        "verification_assignments",
        ["assignee_user_id"],
    )
    op.create_table(
        "verification_assignment_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("review_version", sa.Integer(), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("assignee_user_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("reason", sa.String(24), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "version > 0 AND review_version > 0",
            name=op.f("ck_verification_assignment_events_positive_versions"),
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'",
            name=op.f("ck_verification_assignment_events_valid_digest"),
        ),
        sa.CheckConstraint(
            "(action IN ('assigned','accepted') AND reason IS NULL) OR "
            "(action = 'declined' AND reason IS NOT NULL "
            "AND reason IN ('capacity','conflict','scheduling')) OR "
            "(action = 'cancelled' AND reason IS NOT NULL "
            "AND reason IN ('administrator','review_withdrawn','property_archived'))",
            name=op.f("ck_verification_assignment_events_valid_action_reason"),
        ),
        sa.CheckConstraint(
            "(action IN ('accepted','declined') AND actor_user_id=assignee_user_id) OR "
            "(action IN ('assigned','cancelled') AND actor_user_id<>assignee_user_id)",
            name=op.f("ck_verification_assignment_events_actor_relationship"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id"],
            ["verification_assignments.property_id"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignment_events_property_id_verification_assignments"),
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "review_version"],
            ["review_events.property_id", "review_events.version"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignment_events_property_id_review_events"),
        ),
        sa.ForeignKeyConstraint(
            ["assignee_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignment_events_assignee_user_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            ondelete="RESTRICT",
            name=op.f("fk_verification_assignment_events_actor_user_id_users"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_assignment_events")),
        sa.UniqueConstraint(
            "property_id", "version", name=op.f("uq_verification_assignment_events_property_id")
        ),
    )
    op.create_index(
        "ix_verification_assignment_events_property_id",
        "verification_assignment_events",
        ["property_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_verification_assignment_events_property_id", table_name="verification_assignment_events"
    )
    op.drop_table("verification_assignment_events")
    op.drop_index(
        "ix_verification_assignments_assignee_user_id", table_name="verification_assignments"
    )
    op.drop_table("verification_assignments")
