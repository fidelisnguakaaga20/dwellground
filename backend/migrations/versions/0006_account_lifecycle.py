"""Versioned ordinary-account lifecycle and pending closure requests."""

import sqlalchemy as sa
from alembic import op

revision = "0006_account_lifecycle"
down_revision = "0005_staff_mfa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("lifecycle_version", sa.Integer(), server_default="0", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_users_nonnegative_lifecycle_version"), "users", "lifecycle_version >= 0"
    )
    op.create_table(
        "account_closure_requests",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), primary_key=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_table(
        "account_lifecycle_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "actor_user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
        ),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "action IN ('suspended', 'reactivated', 'closure_requested')",
            name=op.f("ck_account_lifecycle_events_valid_action"),
        ),
        sa.CheckConstraint(
            "(action = 'closure_requested' AND reason = 'user_requested') OR "
            "(action IN ('suspended', 'reactivated') "
            "AND reason IN ('security_review', 'policy_review'))",
            name=op.f("ck_account_lifecycle_events_valid_reason"),
        ),
        sa.CheckConstraint(
            "version > 0", name=op.f("ck_account_lifecycle_events_positive_version")
        ),
        sa.UniqueConstraint("user_id", "version", name=op.f("uq_account_lifecycle_events_user_id")),
    )
    op.create_index("ix_account_lifecycle_events_user_id", "account_lifecycle_events", ["user_id"])


def downgrade() -> None:
    # A downgrade must never reopen closed/suspended accounts or revive credentials.
    op.drop_table("account_lifecycle_events")
    op.drop_table("account_closure_requests")
    op.drop_constraint(op.f("ck_users_nonnegative_lifecycle_version"), "users", type_="check")
    op.drop_column("users", "lifecycle_version")
