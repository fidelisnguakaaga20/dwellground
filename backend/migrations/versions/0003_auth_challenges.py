"""Single-use contact/recovery challenges; local delivery only."""

import sqlalchemy as sa
from alembic import op

revision = "0003_auth_challenges"
down_revision = "0002_auth_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auth_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("purpose", sa.String(20), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name=op.f("uq_auth_challenges_token_hash")),
        sa.CheckConstraint(
            "purpose IN ('verify_email', 'reset_password')",
            name=op.f("ck_auth_challenges_valid_purpose"),
        ),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_auth_challenges_valid_expiry")),
    )
    op.create_index("ix_auth_challenges_user_id", "auth_challenges", ["user_id"])
    op.create_index("ix_auth_challenges_expires_at", "auth_challenges", ["expires_at"])
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"),
        "audit_logs",
        "action IN ('registered', 'login', 'logout', 'logout_all', "
        "'email_verified', 'password_reset')",
    )


def downgrade() -> None:
    # F03-only audit events cannot be represented by the F02 constraint on rollback.
    op.execute("DELETE FROM audit_logs WHERE action IN ('email_verified', 'password_reset')")
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"),
        "audit_logs",
        "action IN ('registered', 'login', 'logout', 'logout_all')",
    )
    op.drop_table("auth_challenges")
