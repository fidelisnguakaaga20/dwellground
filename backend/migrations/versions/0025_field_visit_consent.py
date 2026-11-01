"""Visit proposals and owner consent; no completed findings.
Revision ID: 0025_field_visit_consent
Revises: 0024_evidence_access
"""

import sqlalchemy as sa
from alembic import op

revision = "0025_field_visit_consent"
down_revision = "0024_evidence_access"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE field_visit_schedules (
        property_id UUID NOT NULL,
        version INTEGER NOT NULL,
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_field_visit_schedules PRIMARY KEY (property_id),
        CONSTRAINT ck_field_visit_schedules_bounded_version CHECK (version BETWEEN 1 AND 256),
        CONSTRAINT ck_field_visit_schedules_valid_digest CHECK (digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT fk_field_visit_schedules_property_id_properties FOREIGN KEY(property_id)
REFERENCES properties (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE field_visit_events (
        id UUID NOT NULL,
        property_id UUID NOT NULL,
        version INTEGER NOT NULL,
        assignment_version INTEGER NOT NULL,
        review_version INTEGER NOT NULL,
        context_digest VARCHAR(64) NOT NULL,
        owner_id UUID NOT NULL,
        verifier_id UUID NOT NULL,
        actor_id UUID NOT NULL,
        action VARCHAR(16) NOT NULL,
        starts_at TIMESTAMP WITH TIME ZONE NOT NULL,
        ends_at TIMESTAMP WITH TIME ZONE NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        previous_digest VARCHAR(64),
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_field_visit_events PRIMARY KEY (id),
        CONSTRAINT uq_field_visit_events_property_id UNIQUE (property_id, version),
        CONSTRAINT ck_field_visit_events_bounded_version CHECK (version BETWEEN 1 AND 256),
        CONSTRAINT ck_field_visit_events_source_versions CHECK (assignment_version > 0 AND
review_version > 0),
        CONSTRAINT ck_field_visit_events_valid_digests CHECK (digest ~ '^[0-9a-f]{64}$' AND
context_digest ~ '^[0-9a-f]{64}$' AND (previous_digest IS NULL OR previous_digest ~
'^[0-9a-f]{64}$')),
        CONSTRAINT ck_field_visit_events_linked_history CHECK ((version=1 AND previous_digest
IS NULL) OR (version>1 AND previous_digest IS NOT NULL)),
        CONSTRAINT ck_field_visit_events_valid_action CHECK (action IN
('proposed','consented','declined','cancelled')),
        CONSTRAINT ck_field_visit_events_bounded_window CHECK (ends_at > starts_at AND ends_at
<= starts_at + interval '2 hours'),
        CONSTRAINT ck_field_visit_events_separate_participants CHECK (owner_id <>
verifier_id),
        CONSTRAINT ck_field_visit_events_decision_actor CHECK ((action='proposed' AND
actor_id=verifier_id) OR (action IN ('consented','declined') AND actor_id=owner_id) OR
action='cancelled'),
        CONSTRAINT fk_field_visit_events_property_id_verification_assignme_62e7 FOREIGN
KEY(property_id, assignment_version) REFERENCES verification_assignment_events (property_id,
version) ON DELETE RESTRICT,
        CONSTRAINT fk_field_visit_events_property_id_review_events FOREIGN KEY(property_id,
review_version) REFERENCES review_events (property_id, version) ON DELETE RESTRICT,
        CONSTRAINT fk_field_visit_events_property_id_field_visit_schedules FOREIGN
KEY(property_id) REFERENCES field_visit_schedules (property_id) ON DELETE RESTRICT,
        CONSTRAINT fk_field_visit_events_owner_id_users FOREIGN KEY(owner_id) REFERENCES users
(id) ON DELETE RESTRICT,
        CONSTRAINT fk_field_visit_events_verifier_id_users FOREIGN KEY(verifier_id) REFERENCES
users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_field_visit_events_actor_id_users FOREIGN KEY(actor_id) REFERENCES users
(id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_field_visit_events_property_id ON field_visit_events (property_id)
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM field_visit_schedules")):
        raise RuntimeError("Refusing to discard retained visit history.")
    op.drop_table("field_visit_events")
    op.drop_table("field_visit_schedules")
