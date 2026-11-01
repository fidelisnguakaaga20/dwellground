"""Staff MFA, local activation tickets, backup codes and session-role binding."""

import sqlalchemy as sa
from alembic import op

revision = "0005_staff_mfa"
down_revision = "0004_phone_verification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("auth_sessions", sa.Column("role_fingerprint", sa.String(64)))
    op.add_column("auth_sessions", sa.Column("mfa_authenticated_at", sa.DateTime(timezone=True)))
    # Old sessions lack a trustworthy role snapshot. Require a new sign-in.
    op.execute(
        "UPDATE auth_sessions SET revoked_at = now() "
        "WHERE user_id IS NOT NULL AND revoked_at IS NULL"
    )
    op.create_table(
        "staff_invites",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name=op.f("uq_staff_invites_token_hash")),
        sa.CheckConstraint("expires_at > created_at", name=op.f("ck_staff_invites_valid_expiry")),
    )
    op.create_table(
        "staff_mfa",
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("secret_ciphertext", sa.Text(), nullable=False),
        sa.Column("enrollment_id", sa.Uuid(), nullable=False),
        sa.Column(
            "setup_session_id", sa.Uuid(), sa.ForeignKey("auth_sessions.id", ondelete="SET NULL")
        ),
        sa.Column("enrollment_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("last_counter", sa.BigInteger()),
        sa.Column("setup_attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "setup_attempts BETWEEN 0 AND 5", name=op.f("ck_staff_mfa_bounded_attempts")
        ),
        sa.UniqueConstraint("enrollment_id", name=op.f("uq_staff_mfa_enrollment_id")),
    )
    op.create_table(
        "mfa_backup_codes",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name=op.f("uq_mfa_backup_codes_token_hash")),
    )
    op.create_index("ix_mfa_backup_codes_user_id", "mfa_backup_codes", ["user_id"])
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"),
        "audit_logs",
        "action IN ('registered', 'login', 'logout', 'logout_all', 'email_verified', "
        "'password_reset', 'phone_verified', 'staff_provisioned', 'mfa_setup_started', "
        "'mfa_enrolled', 'mfa_backup_used')",
    )


def downgrade() -> None:
    op.execute(
        "UPDATE auth_sessions SET revoked_at = now() "
        "WHERE user_id IS NOT NULL AND revoked_at IS NULL"
    )
    op.execute(
        "DELETE FROM audit_logs WHERE action IN "
        "('staff_provisioned', 'mfa_setup_started', 'mfa_enrolled', 'mfa_backup_used')"
    )
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"),
        "audit_logs",
        "action IN ('registered', 'login', 'logout', 'logout_all', "
        "'email_verified', 'password_reset', 'phone_verified')",
    )
    op.drop_table("mfa_backup_codes")
    op.drop_table("staff_mfa")
    op.drop_table("staff_invites")
    op.drop_column("auth_sessions", "mfa_authenticated_at")
    op.drop_column("auth_sessions", "role_fingerprint")
