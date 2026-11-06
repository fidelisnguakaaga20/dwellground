"""Closure grace, anonymisation and personal-data download records.
Revision ID: 0043_privacy
Revises: 0042_staff_admin
"""

import sqlalchemy as sa
from alembic import op

revision = "0043_privacy"
down_revision = "0042_staff_admin"
branch_labels = None
depends_on = None
OLD_AUDIT = (
    "'registered', 'login', 'logout', 'logout_all', 'email_verified', 'password_reset', "
    "'phone_verified', 'staff_provisioned', 'mfa_setup_started', 'mfa_enrolled', "
    "'mfa_backup_used', 'staff_invited', 'staff_role_changed', 'mfa_reset'"
)
NEW_AUDIT = OLD_AUDIT + ", 'data_exported'"
OLD_ACTION = "action IN ('suspended', 'reactivated', 'closure_requested')"
NEW_ACTION = (
    "action IN ('suspended', 'reactivated', 'closure_requested', 'closure_cancelled', 'anonymised')"
)
OLD_REASON = (
    "(action = 'closure_requested' AND reason = 'user_requested') OR "
    "(action IN ('suspended', 'reactivated') "
    "AND reason IN ('security_review', 'policy_review'))"
)
NEW_REASON = (
    "(action IN ('closure_requested', 'closure_cancelled') "
    "AND reason = 'user_requested') OR "
    "(action = 'anonymised' AND reason = 'retention_schedule') OR "
    "(action IN ('suspended', 'reactivated') "
    "AND reason IN ('security_review', 'policy_review'))"
)
LIFECYCLE = "account_lifecycle_events"


def constraints(audit, action, reason):
    op.drop_constraint(op.f("ck_audit_logs_valid_action"), "audit_logs", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_logs_valid_action"), "audit_logs", f"action IN ({audit})"
    )
    for name, value in (("valid_action", action), ("valid_reason", reason)):
        op.drop_constraint(op.f(f"ck_{LIFECYCLE}_{name}"), LIFECYCLE, type_="check")
        op.create_check_constraint(op.f(f"ck_{LIFECYCLE}_{name}"), LIFECYCLE, value)


def upgrade():
    op.add_column(
        "account_closure_requests",
        sa.Column("anonymised_at", sa.DateTime(timezone=True), nullable=True),
    )
    constraints(NEW_AUDIT, NEW_ACTION, NEW_REASON)


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM account_closure_requests "
                "WHERE anonymised_at IS NOT NULL) "
                "OR EXISTS (SELECT 1 FROM audit_logs WHERE action = 'data_exported') "
                f"OR EXISTS (SELECT 1 FROM {LIFECYCLE} "
                "WHERE action IN ('closure_cancelled', 'anonymised'))"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained privacy history.")
    constraints(OLD_AUDIT, OLD_ACTION, OLD_REASON)
    op.drop_column("account_closure_requests", "anonymised_at")
