"""Initial verified-phone ownership and local-test OTP challenges."""

import sqlalchemy as sa
from alembic import op

revision = "0004_phone_verification"
down_revision = "0003_auth_challenges"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("verified_phone", sa.String(16)))
    # F03 has no legitimate verified-phone records. Refuse unexpected legacy
    # timestamps rather than silently inventing a number or deleting evidence.
    op.create_unique_constraint(op.f("uq_users_verified_phone"), "users", ["verified_phone"])
    op.create_check_constraint(
        op.f("ck_users_paired_phone_verification"),
        "users",
        "(verified_phone IS NULL AND phone_verified_at IS NULL) OR "
        "(verified_phone IS NOT NULL AND phone_verified_at IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f("ck_users_canonical_phone"),
        "users",
        "verified_phone IS NULL OR verified_phone ~ '^\\+[1-9][0-9]{7,14}$'",
    )
    op.create_table(
        "phone_challenges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "session_id",
            sa.Uuid(),
            sa.ForeignKey("auth_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("phone", sa.String(16), nullable=False),
        sa.Column("code_digest", sa.String(64), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_id", name=op.f("uq_phone_challenges_user_id")),
        sa.CheckConstraint(
            "attempts BETWEEN 0 AND 5", name=op.f("ck_phone_challenges_bounded_attempts")
        ),
        sa.CheckConstraint(
            "expires_at > created_at", name=op.f("ck_phone_challenges_valid_expiry")
        ),
        sa.CheckConstraint(
            "phone ~ '^\\+[1-9][0-9]{7,14}$'", name=op.f("ck_phone_challenges_canonical_phone")
        ),
    )
    op.create_index("ix_phone_challenges_expires_at", "phone_challenges", ["expires_at"])
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"),
        "audit_logs",
        "action IN ('registered', 'login', 'logout', 'logout_all', "
        "'email_verified', 'password_reset', 'phone_verified')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM audit_logs WHERE action = 'phone_verified'")
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"),
        "audit_logs",
        "action IN ('registered', 'login', 'logout', 'logout_all', "
        "'email_verified', 'password_reset')",
    )
    op.drop_table("phone_challenges")
    op.drop_constraint(op.f("ck_users_canonical_phone"), "users", type_="check")
    op.drop_constraint(op.f("ck_users_paired_phone_verification"), "users", type_="check")
    op.drop_constraint(op.f("uq_users_verified_phone"), "users", type_="unique")
    # F03 cannot represent ownership: remove the paired timestamp on rollback.
    op.execute("UPDATE users SET phone_verified_at = NULL")
    op.drop_column("users", "verified_phone")
