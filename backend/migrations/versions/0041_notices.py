"""In-app notices, queued email and SMS deliveries and notice settings.
Revision ID: 0041_notices
Revises: 0040_reports
"""

import sqlalchemy as sa
from alembic import op

revision = "0041_notices"
down_revision = "0040_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE notices (
    id UUID NOT NULL,
    user_id UUID NOT NULL,
    kind VARCHAR(17) NOT NULL,
    link VARCHAR(80) NOT NULL,
    dedupe_key VARCHAR(120),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    read_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_notices PRIMARY KEY (id),
    CONSTRAINT uq_notices_dedupe UNIQUE (user_id, dedupe_key),
    CONSTRAINT ck_notices_kind CHECK (kind IN ('enquiry_message', 'viewing_requested',
        'viewing_updated', 'viewing_reminder', 'report_closed', 'listing_suspended')),
    CONSTRAINT ck_notices_link CHECK (link ~ '^/(account|landlord)/[a-z0-9/-]{1,72}$'),
    CONSTRAINT fk_notices_user_id_users FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE
        RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_notices_unread ON notices (user_id, kind, link) WHERE read_at IS NULL
""")
    op.execute("""
CREATE INDEX ix_notices_user_time ON notices (user_id, created_at)
""")
    op.execute("""
CREATE TABLE notice_deliveries (
    id UUID NOT NULL,
    notice_id UUID NOT NULL,
    channel VARCHAR(5) NOT NULL,
    state VARCHAR(9) NOT NULL,
    attempts INTEGER NOT NULL,
    manual_retries INTEGER NOT NULL,
    next_attempt_at TIMESTAMP WITH TIME ZONE NOT NULL,
    lease_token UUID,
    lease_expires_at TIMESTAMP WITH TIME ZONE,
    last_error VARCHAR(21),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    sent_at TIMESTAMP WITH TIME ZONE,
    CONSTRAINT pk_notice_deliveries PRIMARY KEY (id),
    CONSTRAINT uq_notice_deliveries_channel UNIQUE (notice_id, channel),
    CONSTRAINT ck_notice_deliveries_channel CHECK (channel IN ('email','sms')),
    CONSTRAINT ck_notice_deliveries_state CHECK (state IN ('pending', 'sending', 'sent',
        'failed', 'cancelled')),
    CONSTRAINT ck_notice_deliveries_attempts CHECK (attempts BETWEEN 0 AND 5),
    CONSTRAINT ck_notice_deliveries_manual_retries CHECK (manual_retries BETWEEN 0 AND 3),
    CONSTRAINT ck_notice_deliveries_last_error CHECK (last_error IS NULL OR last_error IN
        ('account_inactive', 'channel_disabled', 'recipient_missing', 'recipient_unsupported',
        'sink_failed')),
    CONSTRAINT ck_notice_deliveries_lease CHECK ((state = 'sending') = (lease_token IS NOT NULL
        AND lease_expires_at IS NOT NULL)),
    CONSTRAINT ck_notice_deliveries_sent CHECK ((state = 'sent') = (sent_at IS NOT NULL)),
    CONSTRAINT fk_notice_deliveries_notice_id_notices FOREIGN KEY(notice_id) REFERENCES notices
        (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_notice_deliveries_due ON notice_deliveries (state, next_attempt_at)
""")
    op.execute("""
CREATE INDEX ix_notice_deliveries_updated ON notice_deliveries (updated_at)
""")
    op.execute("""
CREATE TABLE notification_preferences (
    user_id UUID NOT NULL,
    email BOOLEAN NOT NULL,
    sms BOOLEAN NOT NULL,
    version INTEGER NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_notification_preferences PRIMARY KEY (user_id),
    CONSTRAINT ck_notification_preferences_version CHECK (version BETWEEN 1 AND 1000),
    CONSTRAINT fk_notification_preferences_user_id_users FOREIGN KEY(user_id) REFERENCES users
        (id) ON DELETE RESTRICT
)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM notices) "
                "OR EXISTS (SELECT 1 FROM notification_preferences)"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained notices or notice settings.")
    op.execute("DROP TABLE notification_preferences")
    op.execute("DROP TABLE notice_deliveries")
    op.execute("DROP TABLE notices")
