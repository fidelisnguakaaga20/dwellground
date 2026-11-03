"""Agreed verifier compensation and payment-status metadata.
Revision ID: 0035_compensation
Revises: 0034_finding_review
"""

import sqlalchemy as sa
from alembic import op

revision = "0035_compensation"
down_revision = "0034_finding_review"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE verification_compensations (
    property_id UUID NOT NULL,
    assignment_version INTEGER NOT NULL,
    version INTEGER NOT NULL,
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_verification_compensations PRIMARY KEY (property_id, assignment_version),
CONSTRAINT fk_verification_compensations_property_id_verification__c40c FOREIGN KEY(property_id,
assignment_version) REFERENCES verification_assignment_events (property_id, version) ON DELETE
RESTRICT,
CONSTRAINT ck_verification_compensations_versions CHECK (version BETWEEN 1 AND 4 AND
assignment_version > 1),
CONSTRAINT ck_verification_compensations_digest CHECK (digest ~ '^[0-9a-f]{64}$')
)
""")
    op.execute("""
CREATE TABLE verification_compensation_events (
    id UUID NOT NULL,
    property_id UUID NOT NULL,
    assignment_version INTEGER NOT NULL,
    version INTEGER NOT NULL,
    verifier_id UUID NOT NULL,
    assigner_id UUID NOT NULL,
    actor_id UUID NOT NULL,
    action VARCHAR(12) NOT NULL,
    amount_kobo BIGINT NOT NULL,
    currency VARCHAR(3) NOT NULL,
    withhold_reason VARCHAR(24),
    payment_reference VARCHAR(40),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL,
    previous_digest VARCHAR(64),
    digest VARCHAR(64) NOT NULL,
    CONSTRAINT pk_verification_compensation_events PRIMARY KEY (id),
CONSTRAINT uq_verification_compensation_events_property_id UNIQUE (property_id,
assignment_version, version),
CONSTRAINT fk_verification_compensation_events_property_id_verific_25cc FOREIGN KEY(property_id,
assignment_version) REFERENCES verification_compensations (property_id, assignment_version) ON
DELETE RESTRICT,
CONSTRAINT ck_verification_compensation_events_versions CHECK (version BETWEEN 1 AND 4 AND
assignment_version > 1),
CONSTRAINT ck_verification_compensation_events_action CHECK (action IN
('agreed','acknowledged','approved','withheld','paid') AND (version = 1) = (action = 'agreed')),
CONSTRAINT ck_verification_compensation_events_amount CHECK (currency = 'NGN' AND amount_kobo
BETWEEN 100 AND 100000000 AND mod(amount_kobo, 100) = 0),
CONSTRAINT ck_verification_compensation_events_actors CHECK (verifier_id <> assigner_id AND
((action = 'acknowledged' AND actor_id = verifier_id) OR (action <> 'acknowledged' AND actor_id =
assigner_id))),
CONSTRAINT ck_verification_compensation_events_shape CHECK (((action = 'withheld') =
(withhold_reason IS NOT NULL)) AND (withhold_reason IS NULL OR withhold_reason IN
('duplicate_submission','fabricated_evidence','incomplete_work','duty_cancelled')) AND ((action =
'paid') = (payment_reference IS NOT NULL)) AND (payment_reference IS NULL OR payment_reference ~
'^[A-Za-z0-9-]{6,40}$')),
CONSTRAINT ck_verification_compensation_events_history_link CHECK ((version = 1 AND
previous_digest IS NULL) OR (version > 1 AND previous_digest ~ '^[0-9a-f]{64}$')),
CONSTRAINT ck_verification_compensation_events_digest CHECK (digest ~ '^[0-9a-f]{64}$'),
CONSTRAINT fk_verification_compensation_events_verifier_id_users FOREIGN KEY(verifier_id)
REFERENCES users (id) ON DELETE RESTRICT,
CONSTRAINT fk_verification_compensation_events_assigner_id_users FOREIGN KEY(assigner_id)
REFERENCES users (id) ON DELETE RESTRICT,
CONSTRAINT fk_verification_compensation_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES
users (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_verification_compensation_events_property_id ON verification_compensation_events
(property_id)
""")


def downgrade():
    retained = (
        op.get_bind()
        .execute(sa.text("SELECT EXISTS (SELECT 1 FROM verification_compensations)"))
        .scalar()
    )
    if retained:
        raise RuntimeError("Refusing to delete retained compensation history.")
    op.execute("DROP TABLE verification_compensation_events")
    op.execute("DROP TABLE verification_compensations")
