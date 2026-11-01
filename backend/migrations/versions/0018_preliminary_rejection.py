"""Retained preliminary rejection and transactional assignment cancellation.

Revision ID: 0018_preliminary_rejection
Revises: 0017_assignment_deadlines
"""

import sqlalchemy as sa
from alembic import op

revision = "0018_preliminary_rejection"
down_revision = "0017_assignment_deadlines"
branch_labels = None
depends_on = None


def constraints(include_rejected):
    for table, name, condition in (
        (
            "listing_reviews",
            "valid_state",
            "state IN ('draft','submitted','archived'"
            + (",'rejected'" if include_rejected else "")
            + ")",
        ),
        (
            "review_events",
            "valid_action",
            "action IN ('submitted','withdrawn','archived'"
            + (",'rejected'" if include_rejected else "")
            + ")",
        ),
        (
            "verification_assignment_events",
            "valid_action_reason",
            "(action IN ('assigned','accepted') AND reason IS NULL) OR "
            "(action = 'declined' AND reason IS NOT NULL "
            "AND reason IN ('capacity','conflict','scheduling')) OR "
            "(action = 'cancelled' AND reason IS NOT NULL "
            "AND reason IN ('administrator','review_withdrawn','property_archived'"
            + (",'review_rejected'" if include_rejected else "")
            + "))",
        ),
    ):
        full = op.f(f"ck_{table}_{name}")
        op.drop_constraint(full, table, type_="check")
        op.create_check_constraint(full, table, condition)


def upgrade():
    constraints(True)
    op.create_table(
        "review_rejections",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("property_id", sa.Uuid(), nullable=False),
        sa.Column("source_version", sa.Integer(), nullable=False),
        sa.Column("decision_version", sa.Integer(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("context_digest", sa.String(64), nullable=False),
        sa.Column("reason", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_review_rejections")),
        sa.UniqueConstraint(
            "property_id", "source_version", name=op.f("uq_review_rejections_property_id")
        ),
        sa.UniqueConstraint(
            "property_id", "decision_version", name="uq_review_rejections_decision"
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "source_version"],
            ["review_events.property_id", "review_events.version"],
            name="fk_review_rejections_source",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["property_id", "decision_version"],
            ["review_events.property_id", "review_events.version"],
            name="fk_review_rejections_decision",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_review_rejections_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "source_version > 0 AND decision_version = source_version + 1",
            name=op.f("ck_review_rejections_valid_versions"),
        ),
        sa.CheckConstraint(
            "reason IN ('capacity','unsupported_request','duplicate_request')",
            name=op.f("ck_review_rejections_valid_reason"),
        ),
        sa.CheckConstraint(
            "context_digest ~ '^[0-9a-f]{64}$'", name=op.f("ck_review_rejections_valid_digest")
        ),
    )


def downgrade():
    connection = op.get_bind()
    if connection.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM review_rejections) OR "
            "EXISTS (SELECT 1 FROM review_events WHERE action='rejected') OR "
            "EXISTS (SELECT 1 FROM listing_reviews WHERE state='rejected') OR "
            "EXISTS (SELECT 1 FROM verification_assignment_events WHERE reason='review_rejected')"
        )
    ):
        raise RuntimeError(
            "Refusing downgrade that would discard rejection history or reopen handled work."
        )
    op.drop_table("review_rejections")
    constraints(False)
