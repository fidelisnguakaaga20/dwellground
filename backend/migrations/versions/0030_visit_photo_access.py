"""Separate retained session-bound visit-photo viewing grants.
Revision ID: 0030_visit_photo_access
Revises: 0029_visit_photo_rasters
"""

import sqlalchemy as sa
from alembic import op

revision = "0030_visit_photo_access"
down_revision = "0029_visit_photo_rasters"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""

CREATE TABLE visit_photo_access_grants (
        id UUID NOT NULL,
        actor_id UUID NOT NULL,
        session_id UUID NOT NULL,
        property_id UUID NOT NULL,
        photo_id UUID NOT NULL,
        page_id UUID NOT NULL,
        review_version INTEGER NOT NULL,
        assignment_version INTEGER NOT NULL,
        visit_version INTEGER NOT NULL,
        consent_version INTEGER NOT NULL,
        policy_version INTEGER NOT NULL,
        binding_digest VARCHAR(64) NOT NULL,
        grant_digest VARCHAR(64) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        authorized_until TIMESTAMP WITH TIME ZONE NOT NULL,
        revoked_at TIMESTAMP WITH TIME ZONE,
        CONSTRAINT pk_visit_photo_access_grants PRIMARY KEY (id),
        CONSTRAINT fk_visit_photo_access_grants_property_id_field_visit_events FOREIGN
KEY(property_id, visit_version) REFERENCES field_visit_events (property_id, version) ON
DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_access_grants_property_id_visit_photo_co_014a FOREIGN
KEY(property_id, consent_version) REFERENCES visit_photo_consent_events (property_id,
version) ON DELETE RESTRICT,
        CONSTRAINT ck_visit_photo_access_grants_versions CHECK (review_version > 0 AND
assignment_version > 0 AND visit_version > 0 AND consent_version > 0),
        CONSTRAINT ck_visit_photo_access_grants_expiry CHECK (expires_at > created_at
AND expires_at <= created_at + interval '300 seconds' AND expires_at <=
authorized_until),
        CONSTRAINT ck_visit_photo_access_grants_revocation CHECK (revoked_at IS NULL OR
revoked_at >= created_at),
        CONSTRAINT ck_visit_photo_access_grants_digests CHECK (binding_digest ~
'^[a-f0-9]{64}$' AND grant_digest ~ '^[a-f0-9]{64}$'),
        CONSTRAINT fk_visit_photo_access_grants_actor_id_users FOREIGN KEY(actor_id)
REFERENCES users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_access_grants_property_id_properties FOREIGN
KEY(property_id) REFERENCES properties (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_access_grants_photo_id_visit_photos FOREIGN
KEY(photo_id) REFERENCES visit_photos (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_access_grants_page_id_visit_photo_derivatives FOREIGN
KEY(page_id) REFERENCES visit_photo_derivatives (id) ON DELETE RESTRICT,
        CONSTRAINT fk_visit_photo_access_grants_policy_version_evidence_po_22ae FOREIGN
KEY(policy_version) REFERENCES evidence_policy_revisions (version) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_access_grants_actor_id ON visit_photo_access_grants
(actor_id)
""")
    op.execute("""
CREATE INDEX ix_visit_photo_access_grants_photo_id ON visit_photo_access_grants
(photo_id)
""")
    op.execute("""

CREATE TABLE visit_photo_access_events (
        id UUID NOT NULL,
        grant_id UUID NOT NULL,
        sequence INTEGER NOT NULL,
        action VARCHAR(8) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_visit_photo_access_events PRIMARY KEY (id),
        CONSTRAINT uq_visit_photo_access_events_grant_id UNIQUE (grant_id, sequence),
        CONSTRAINT ck_visit_photo_access_events_sequence CHECK (sequence BETWEEN 1 AND
1000),
        CONSTRAINT ck_visit_photo_access_events_action CHECK (action IN
('issued','read','denied','revoked')),
        CONSTRAINT ck_visit_photo_access_events_digest CHECK (digest ~
'^[a-f0-9]{64}$'),
        CONSTRAINT fk_visit_photo_access_events_grant_id_visit_photo_access_grants
FOREIGN KEY(grant_id) REFERENCES visit_photo_access_grants (id) ON DELETE RESTRICT
)

""")
    op.execute("""
CREATE INDEX ix_visit_photo_access_events_grant_id ON visit_photo_access_events
(grant_id)
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM visit_photo_access_grants")):
        raise RuntimeError("Refusing to discard retained visit-photo access history.")
    op.drop_table("visit_photo_access_events")
    op.drop_table("visit_photo_access_grants")
