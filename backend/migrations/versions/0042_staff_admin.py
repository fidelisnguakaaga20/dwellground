"""Staff administration history and in-app staff invitations.
Revision ID: 0042_staff_admin
Revises: 0041_notices
"""

import sqlalchemy as sa
from alembic import op

revision = "0042_staff_admin"
down_revision = "0041_notices"
branch_labels = None
depends_on = None
OLD_ACTIONS = (
    "'registered', 'login', 'logout', 'logout_all', 'email_verified', 'password_reset', "
    "'phone_verified', 'staff_provisioned', 'mfa_setup_started', 'mfa_enrolled', "
    "'mfa_backup_used'"
)
NEW_ACTIONS = OLD_ACTIONS + ", 'staff_invited', 'staff_role_changed', 'mfa_reset'"


def audit_actions(values):
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"), "audit_logs", f"action IN ({values})"
    )


def upgrade():
    op.execute("""
CREATE TABLE staff_events (
    id UUID NOT NULL,
    actor_id UUID NOT NULL,
    user_id UUID NOT NULL,
    request_id UUID NOT NULL,
    action VARCHAR(20) NOT NULL,
    reason VARCHAR(20) NOT NULL,
    previous_role VARCHAR(32),
    role VARCHAR(32) NOT NULL,
    version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_staff_events PRIMARY KEY (id),
    CONSTRAINT ck_staff_events_valid_action CHECK (action IN ('invited', 'invite_resent',
        'role_changed', 'suspended', 'reactivated', 'mfa_reset')),
    CONSTRAINT ck_staff_events_valid_reason CHECK (reason IN ('new_staff', 'role_change',
        'lost_device', 'security_review', 'policy_review', 'left_team')),
    CONSTRAINT ck_staff_events_operational_roles CHECK (role IN ('administrator',
        'property_verifier', 'field_reporter') AND (previous_role IS NULL OR previous_role IN
        ('administrator', 'property_verifier', 'field_reporter'))),
    CONSTRAINT ck_staff_events_role_change_shape CHECK ((action = 'role_changed') =
        (previous_role IS NOT NULL AND previous_role <> role)),
    CONSTRAINT ck_staff_events_not_self CHECK (actor_id <> user_id),
    CONSTRAINT ck_staff_events_positive_version CHECK (version > 0),
    CONSTRAINT uq_staff_events_user_id UNIQUE (user_id, version),
    CONSTRAINT uq_staff_events_request UNIQUE (actor_id, request_id),
    CONSTRAINT fk_staff_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id) ON
        DELETE RESTRICT,
    CONSTRAINT fk_staff_events_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON
        DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_staff_events_user_id ON staff_events (user_id)
""")
    op.add_column(
        "staff_invites",
        sa.Column("choose_password", sa.Boolean(), server_default="false", nullable=False),
    )
    audit_actions(NEW_ACTIONS)


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM staff_events) "
                "OR EXISTS (SELECT 1 FROM staff_invites WHERE choose_password) "
                "OR EXISTS (SELECT 1 FROM audit_logs WHERE action IN "
                "('staff_invited', 'staff_role_changed', 'mfa_reset'))"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained staff administration history.")
    audit_actions(OLD_ACTIONS)
    op.drop_column("staff_invites", "choose_password")
    op.execute("DROP TABLE staff_events")
