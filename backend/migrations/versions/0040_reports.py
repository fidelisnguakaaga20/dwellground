"""Private user reports, moderation history, rental outcomes and viewing feedback.
Revision ID: 0040_reports
Revises: 0039_viewings
"""

import sqlalchemy as sa
from alembic import op

revision = "0040_reports"
down_revision = "0039_viewings"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE user_reports (
    id UUID NOT NULL,
    reporter_id UUID NOT NULL,
    request_id UUID NOT NULL,
    subject VARCHAR(7) NOT NULL,
    subject_id UUID NOT NULL,
    property_id UUID NOT NULL,
    reported_id UUID NOT NULL,
    reason VARCHAR(18) NOT NULL,
    note VARCHAR(1000) NOT NULL,
    state VARCHAR(9) NOT NULL,
    assigned_id UUID,
    resolution VARCHAR(22),
    version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_user_reports PRIMARY KEY (id),
    CONSTRAINT uq_user_reports_reporter_id UNIQUE (reporter_id, request_id),
    CONSTRAINT ck_user_reports_participants CHECK (reporter_id <> reported_id),
    CONSTRAINT ck_user_reports_subject CHECK (subject IN ('listing', 'enquiry', 'viewing')),
    CONSTRAINT ck_user_reports_reason CHECK (reason IN ('false_availability', 'impersonation',
        'hidden_charges', 'misleading_photos', 'wrong_address', 'suspicious_payment',
        'abusive_conduct', 'unsafe_viewing')),
    CONSTRAINT ck_user_reports_state CHECK (state IN ('open', 'reviewing', 'resolved',
        'withdrawn')),
    CONSTRAINT ck_user_reports_note CHECK (char_length(note) <= 1000),
    CONSTRAINT ck_user_reports_resolution CHECK ((state = 'open' AND assigned_id IS NULL AND
        resolution IS NULL) OR (state = 'withdrawn' AND resolution IS NULL) OR (state = 'reviewing'
        AND assigned_id IS NOT NULL AND resolution IS NULL) OR (state = 'resolved' AND assigned_id
        IS NOT NULL AND resolution IN ('action_taken', 'no_breach_found',
        'not_enough_information'))),
    CONSTRAINT ck_user_reports_version CHECK (version BETWEEN 1 AND 100),
    CONSTRAINT fk_user_reports_reporter_id_users FOREIGN KEY(reporter_id) REFERENCES users (id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_user_reports_property_id_properties FOREIGN KEY(property_id) REFERENCES
        properties (id) ON DELETE RESTRICT,
    CONSTRAINT fk_user_reports_reported_id_users FOREIGN KEY(reported_id) REFERENCES users (id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_user_reports_assigned_id_users FOREIGN KEY(assigned_id) REFERENCES users (id)
        ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE UNIQUE INDEX ix_user_reports_one_active ON user_reports (reporter_id, subject, subject_id)
        WHERE state IN ('open','reviewing')
""")
    op.execute("""
CREATE INDEX ix_user_reports_property_id ON user_reports (property_id)
""")
    op.execute("""
CREATE INDEX ix_user_reports_reported_id ON user_reports (reported_id)
""")
    op.execute("""
CREATE INDEX ix_user_reports_reporter_time ON user_reports (reporter_id, created_at)
""")
    op.execute("""
CREATE INDEX ix_user_reports_state_time ON user_reports (state, created_at)
""")
    op.execute("""
CREATE TABLE user_report_events (
    id UUID NOT NULL,
    report_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    actor_id UUID NOT NULL,
    action VARCHAR(17) NOT NULL,
    detail VARCHAR(22),
    staff_note VARCHAR(500),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_user_report_events PRIMARY KEY (id),
    CONSTRAINT uq_user_report_events_sequence UNIQUE (report_id, sequence),
    CONSTRAINT ck_user_report_events_sequence CHECK (sequence BETWEEN 1 AND 100),
    CONSTRAINT ck_user_report_events_action CHECK (action IN ('filed', 'withdrawn', 'claimed',
        'suspended_listing', 'resolved')),
    CONSTRAINT ck_user_report_events_staff_note CHECK (char_length(staff_note) <= 500),
    CONSTRAINT fk_user_report_events_report_id_user_reports FOREIGN KEY(report_id) REFERENCES
        user_reports (id) ON DELETE RESTRICT,
    CONSTRAINT fk_user_report_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users (id)
        ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE rental_outcomes (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    tenant_id UUID NOT NULL,
    owner_id UUID NOT NULL,
    tenant_reported_at TIMESTAMP WITH TIME ZONE,
    owner_reported_at TIMESTAMP WITH TIME ZONE,
    review VARCHAR(13),
    reviewed_by UUID,
    reviewed_at TIMESTAMP WITH TIME ZONE,
    version INTEGER NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_rental_outcomes PRIMARY KEY (id),
    CONSTRAINT uq_rental_outcomes_property_id UNIQUE (property_id, tenant_id),
    CONSTRAINT ck_rental_outcomes_participants CHECK (tenant_id <> owner_id),
    CONSTRAINT ck_rental_outcomes_review CHECK ((review IS NULL AND reviewed_by IS NULL AND
        reviewed_at IS NULL) OR (review IN ('confirmed','not_confirmed') AND reviewed_by IS NOT NULL
        AND reviewed_at IS NOT NULL)),
    CONSTRAINT ck_rental_outcomes_version CHECK (version BETWEEN 1 AND 100),
    CONSTRAINT fk_rental_outcomes_property_id_properties FOREIGN KEY(property_id) REFERENCES
        properties (id) ON DELETE RESTRICT,
    CONSTRAINT fk_rental_outcomes_tenant_id_users FOREIGN KEY(tenant_id) REFERENCES users (id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_rental_outcomes_owner_id_users FOREIGN KEY(owner_id) REFERENCES users (id) ON
        DELETE RESTRICT,
    CONSTRAINT fk_rental_outcomes_reviewed_by_users FOREIGN KEY(reviewed_by) REFERENCES users
        (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_rental_outcomes_owner_id ON rental_outcomes (owner_id)
""")
    op.execute("""
CREATE INDEX ix_rental_outcomes_tenant_id ON rental_outcomes (tenant_id)
""")
    op.execute("""
CREATE TABLE rental_outcome_events (
    id UUID NOT NULL,
    outcome_id UUID NOT NULL,
    sequence INTEGER NOT NULL,
    actor_id UUID NOT NULL,
    action VARCHAR(22) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_rental_outcome_events PRIMARY KEY (id),
    CONSTRAINT uq_rental_outcome_events_sequence UNIQUE (outcome_id, sequence),
    CONSTRAINT ck_rental_outcome_events_sequence CHECK (sequence BETWEEN 1 AND 100),
    CONSTRAINT ck_rental_outcome_events_action CHECK (action IN ('tenant_reported',
        'tenant_retracted', 'owner_reported', 'owner_retracted', 'reviewed_confirmed',
        'reviewed_not_confirmed')),
    CONSTRAINT fk_rental_outcome_events_outcome_id_rental_outcomes FOREIGN KEY(outcome_id)
        REFERENCES rental_outcomes (id) ON DELETE RESTRICT,
    CONSTRAINT fk_rental_outcome_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users
        (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE viewing_feedback (
    id UUID NOT NULL,
    viewing_id UUID NOT NULL,
    author VARCHAR(6) NOT NULL,
    author_id UUID NOT NULL,
    rating INTEGER NOT NULL,
    comment VARCHAR(500) NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    CONSTRAINT pk_viewing_feedback PRIMARY KEY (id),
    CONSTRAINT uq_viewing_feedback_author UNIQUE (viewing_id, author),
    CONSTRAINT ck_viewing_feedback_author CHECK (author IN ('tenant','owner')),
    CONSTRAINT ck_viewing_feedback_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT ck_viewing_feedback_comment CHECK (char_length(comment) <= 500),
    CONSTRAINT fk_viewing_feedback_viewing_id_viewings FOREIGN KEY(viewing_id) REFERENCES
        viewings (id) ON DELETE RESTRICT,
    CONSTRAINT fk_viewing_feedback_author_id_users FOREIGN KEY(author_id) REFERENCES users (id)
        ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_viewing_feedback_time ON viewing_feedback (created_at)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(
            sa.text(
                "SELECT EXISTS (SELECT 1 FROM user_reports) "
                "OR EXISTS (SELECT 1 FROM rental_outcomes) "
                "OR EXISTS (SELECT 1 FROM viewing_feedback)"
            )
        )
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained reports, outcomes or feedback.")
    op.execute("DROP TABLE viewing_feedback")
    op.execute("DROP TABLE rental_outcome_events")
    op.execute("DROP TABLE rental_outcomes")
    op.execute("DROP TABLE user_report_events")
    op.execute("DROP TABLE user_reports")
