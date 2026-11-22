"""Google sign-in for ordinary accounts (SRS-A-002, decision 192).

Revision ID: 0047_google_sign_in
Revises: 0046_stay_demand
"""

import sqlalchemy as sa
from alembic import op

revision = "0047_google_sign_in"
down_revision = "0046_stay_demand"
branch_labels = None
depends_on = None
OLD_AUDIT = (
    "'registered', 'login', 'logout', 'logout_all', 'email_verified', 'password_reset', "
    "'phone_verified', 'staff_provisioned', 'mfa_setup_started', 'mfa_enrolled', "
    "'mfa_backup_used', 'staff_invited', 'staff_role_changed', 'mfa_reset', 'data_exported'"
)
NEW_AUDIT = OLD_AUDIT + ", 'google_linked', 'google_unlinked'"


def audit(actions):
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"), "audit_logs", f"action IN ({actions})"
    )


def upgrade():
    op.add_column(
        "users",
        sa.Column("has_password", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column(
        "auth_sessions",
        sa.Column("google_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )
    audit(NEW_AUDIT)
    op.execute("""
CREATE TABLE external_identities (
    id UUID NOT NULL,
    user_id UUID NOT NULL,
    provider VARCHAR(16) NOT NULL,
    subject VARCHAR(255) NOT NULL,
    email_at_link VARCHAR(254) NOT NULL,
    linked_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_external_identities PRIMARY KEY (id),
    CONSTRAINT ck_external_identities_valid_provider CHECK (provider = 'google'),
    CONSTRAINT uq_external_identities_provider_subject UNIQUE (provider, subject),
    CONSTRAINT uq_external_identities_user_provider UNIQUE (user_id, provider),
    CONSTRAINT fk_external_identities_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
        ON DELETE CASCADE
)
""")
    op.execute("""
CREATE TABLE google_attempts (
    id UUID NOT NULL,
    state_hash VARCHAR(64) NOT NULL,
    nonce VARCHAR(64) NOT NULL,
    code_verifier VARCHAR(128) NOT NULL,
    purpose VARCHAR(16) NOT NULL,
    goal VARCHAR(32),
    session_id UUID,
    user_id UUID,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    used_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_google_attempts PRIMARY KEY (id),
    CONSTRAINT uq_google_attempts_state_hash UNIQUE (state_hash),
    CONSTRAINT ck_google_attempts_valid_purpose CHECK (purpose IN ('sign_in', 'link', 'confirm')),
    CONSTRAINT ck_google_attempts_valid_expiry CHECK (expires_at > created_at),
    CONSTRAINT ck_google_attempts_session_for_signed_in_purposes
        CHECK ((purpose = 'sign_in') = (session_id IS NULL AND user_id IS NULL)),
    CONSTRAINT fk_google_attempts_session_id_auth_sessions FOREIGN KEY(session_id)
        REFERENCES auth_sessions (id) ON DELETE CASCADE,
    CONSTRAINT fk_google_attempts_user_id_users FOREIGN KEY(user_id) REFERENCES users (id)
        ON DELETE CASCADE
)
""")
    op.execute("CREATE INDEX ix_google_attempts_user_id ON google_attempts (user_id)")
    op.execute("CREATE INDEX ix_google_attempts_expires_at ON google_attempts (expires_at)")


def downgrade():
    bind = op.get_bind()
    linked = bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM external_identities)")).scalar()
    without_password = bind.execute(
        sa.text("SELECT EXISTS (SELECT 1 FROM users WHERE NOT has_password)")
    ).scalar()
    if linked or without_password:
        raise RuntimeError("Refusing to remove Google sign-in while accounts depend on it.")
    op.execute("DROP TABLE google_attempts")
    op.execute("DROP TABLE external_identities")
    op.execute("DELETE FROM audit_logs WHERE action IN ('google_linked', 'google_unlinked')")
    audit(OLD_AUDIT)
    op.drop_column("auth_sessions", "google_confirmed_at")
    op.drop_column("users", "has_password")
