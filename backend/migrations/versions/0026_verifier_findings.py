"""Independent preliminary verifier observations, never approved outcomes.
Revision ID: 0026_verifier_findings
Revises: 0025_field_visit_consent
"""

import sqlalchemy as sa
from alembic import op

revision = "0026_verifier_findings"
down_revision = "0025_field_visit_consent"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE verification_findings (
        property_id UUID NOT NULL,
        category VARCHAR(20) NOT NULL,
        version INTEGER NOT NULL,
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_verification_findings PRIMARY KEY (property_id, category),
        CONSTRAINT ck_verification_findings_bounded_version CHECK (version BETWEEN 1 AND 256),
        CONSTRAINT ck_verification_findings_category CHECK (category IN
('identity','letting_authority','photo_location','property_visit')),
        CONSTRAINT ck_verification_findings_digest CHECK (digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT fk_verification_findings_property_id_properties FOREIGN KEY(property_id)
REFERENCES properties (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE TABLE verification_finding_events (
        id UUID NOT NULL,
        property_id UUID NOT NULL,
        category VARCHAR(20) NOT NULL,
        version INTEGER NOT NULL,
        review_version INTEGER NOT NULL,
        assignment_version INTEGER NOT NULL,
        context_digest VARCHAR(64) NOT NULL,
        policy_version INTEGER NOT NULL,
        policy_digest VARCHAR(64) NOT NULL,
        owner_id UUID NOT NULL,
        verifier_id UUID NOT NULL,
        actor_id UUID NOT NULL,
        grant_id UUID,
        binding_digest VARCHAR(64),
        attested BOOLEAN NOT NULL,
        action VARCHAR(12) NOT NULL,
        outcome VARCHAR(20) NOT NULL,
        reason VARCHAR(24) NOT NULL,
        observed_at TIMESTAMP WITH TIME ZONE NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        previous_digest VARCHAR(64),
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_verification_finding_events PRIMARY KEY (id),
        CONSTRAINT uq_verification_finding_events_property_id UNIQUE (property_id, category,
version),
        CONSTRAINT fk_verification_finding_events_property_id_verification_3a32 FOREIGN
KEY(property_id, category) REFERENCES verification_findings (property_id, category) ON DELETE
RESTRICT,
        CONSTRAINT fk_verification_finding_events_property_id_review_events FOREIGN
KEY(property_id, review_version) REFERENCES review_events (property_id, version) ON DELETE
RESTRICT,
        CONSTRAINT fk_verification_finding_events_property_id_verification_ec69 FOREIGN
KEY(property_id, assignment_version) REFERENCES verification_assignment_events (property_id,
version) ON DELETE RESTRICT,
        CONSTRAINT ck_verification_finding_events_versions CHECK (version BETWEEN 1 AND 256
AND review_version > 0 AND assignment_version > 0),
        CONSTRAINT ck_verification_finding_events_action CHECK (action IN
('draft','submitted','withdrawn','cancelled')),
        CONSTRAINT ck_verification_finding_events_actors CHECK (owner_id <> verifier_id AND
(action='cancelled' OR actor_id=verifier_id)),
        CONSTRAINT ck_verification_finding_events_dates CHECK (expires_at > observed_at AND
created_at >= observed_at),
        CONSTRAINT ck_verification_finding_events_history_link CHECK ((version=1 AND
previous_digest IS NULL) OR (version>1 AND previous_digest IS NOT NULL)),
        CONSTRAINT ck_verification_finding_events_digests CHECK (digest ~ '^[0-9a-f]{64}$' AND
context_digest ~ '^[0-9a-f]{64}$' AND policy_digest ~ '^[0-9a-f]{64}$' AND (previous_digest IS
NULL OR previous_digest ~ '^[0-9a-f]{64}$')),
        CONSTRAINT ck_verification_finding_events_outcome_source CHECK
((outcome='not_established' AND grant_id IS NULL AND binding_digest IS NULL AND NOT attested
AND reason IN ('evidence_missing','unable_to_review','visit_pending')) OR (outcome IN
('supports_review','inconsistent') AND grant_id IS NOT NULL AND binding_digest IS NOT NULL AND
binding_digest ~ '^[0-9a-f]{64}$' AND attested AND ((outcome='supports_review' AND
reason='review_observation') OR (outcome='inconsistent' AND reason='evidence_conflict')))),
        CONSTRAINT ck_verification_finding_events_visit_boundary CHECK
((category='property_visit' AND outcome='not_established') OR (category<>'property_visit' AND
reason<>'visit_pending')),
        CONSTRAINT fk_verification_finding_events_policy_version_evidence__d078 FOREIGN
KEY(policy_version) REFERENCES evidence_policy_revisions (version) ON DELETE RESTRICT,
        CONSTRAINT fk_verification_finding_events_owner_id_users FOREIGN KEY(owner_id)
REFERENCES users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_verification_finding_events_verifier_id_users FOREIGN KEY(verifier_id)
REFERENCES users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_verification_finding_events_actor_id_users FOREIGN KEY(actor_id)
REFERENCES users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_verification_finding_events_grant_id_evidence_access_grants FOREIGN
KEY(grant_id) REFERENCES evidence_access_grants (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_verification_finding_events_property_id ON verification_finding_events
(property_id)
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM verification_findings")):
        raise RuntimeError("Refusing to discard retained finding history.")
    op.drop_table("verification_finding_events")
    op.drop_table("verification_findings")
