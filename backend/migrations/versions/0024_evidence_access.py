"""Temporary session-bound derivative grants and retained audit history.
Revision ID: 0024_evidence_access
Revises: 0023_evidence_derivatives
"""

import sqlalchemy as sa
from alembic import op

revision = "0024_evidence_access"
down_revision = "0023_evidence_derivatives"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
CREATE TABLE evidence_access_grants (
        id UUID NOT NULL,
        actor_id UUID NOT NULL,
        session_id UUID NOT NULL,
        property_id UUID NOT NULL,
        category VARCHAR(20) NOT NULL,
        photo_id UUID,
        page_id UUID,
        review_version INTEGER NOT NULL,
        assignment_version INTEGER NOT NULL,
        policy_version INTEGER NOT NULL,
        binding_digest VARCHAR(64) NOT NULL,
        grant_digest VARCHAR(64) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
        revoked_at TIMESTAMP WITH TIME ZONE,
        CONSTRAINT pk_evidence_access_grants PRIMARY KEY (id),
        CONSTRAINT ck_evidence_access_grants_category CHECK (category IN
('photo_review','identity','letting_authority')),
        CONSTRAINT ck_evidence_access_grants_resource_kind CHECK ((category='photo_review' AND
photo_id IS NOT NULL AND page_id IS NULL) OR (category IN ('identity','letting_authority') AND
page_id IS NOT NULL AND photo_id IS NULL)),
        CONSTRAINT ck_evidence_access_grants_versions CHECK (review_version > 0 AND
assignment_version > 0),
        CONSTRAINT ck_evidence_access_grants_bounded_expiry CHECK (expires_at > created_at AND
expires_at <= created_at + interval '300 seconds'),
        CONSTRAINT ck_evidence_access_grants_revocation CHECK (revoked_at IS NULL OR
revoked_at >= created_at),
        CONSTRAINT ck_evidence_access_grants_digests CHECK (binding_digest ~ '^[0-9a-f]{64}$'
AND grant_digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT fk_evidence_access_grants_actor_id_users FOREIGN KEY(actor_id) REFERENCES
users (id) ON DELETE RESTRICT,
        CONSTRAINT fk_evidence_access_grants_property_id_properties FOREIGN KEY(property_id)
REFERENCES properties (id) ON DELETE RESTRICT,
        CONSTRAINT fk_evidence_access_grants_photo_id_property_photos FOREIGN KEY(photo_id)
REFERENCES property_photos (id) ON DELETE RESTRICT,
        CONSTRAINT fk_evidence_access_grants_page_id_evidence_derivative_pages FOREIGN
KEY(page_id) REFERENCES evidence_derivative_pages (id) ON DELETE RESTRICT,
        CONSTRAINT fk_evidence_access_grants_policy_version_evidence_polic_574c FOREIGN
KEY(policy_version) REFERENCES evidence_policy_revisions (version) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_access_grants_actor_id ON evidence_access_grants (actor_id)
""")
    op.execute("""
CREATE TABLE evidence_access_events (
        id UUID NOT NULL,
        grant_id UUID NOT NULL,
        sequence INTEGER NOT NULL,
        action VARCHAR(8) NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE NOT NULL,
        digest VARCHAR(64) NOT NULL,
        CONSTRAINT pk_evidence_access_events PRIMARY KEY (id),
        CONSTRAINT uq_evidence_access_events_grant_id UNIQUE (grant_id, sequence),
        CONSTRAINT ck_evidence_access_events_sequence CHECK (sequence BETWEEN 1 AND 1000),
        CONSTRAINT ck_evidence_access_events_action CHECK (action IN
('issued','read','denied','revoked')),
        CONSTRAINT ck_evidence_access_events_digest CHECK (digest ~ '^[0-9a-f]{64}$'),
        CONSTRAINT fk_evidence_access_events_grant_id_evidence_access_grants FOREIGN
KEY(grant_id) REFERENCES evidence_access_grants (id) ON DELETE RESTRICT
)
""")
    op.execute("""
CREATE INDEX ix_evidence_access_events_grant_id ON evidence_access_events (grant_id)
""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM evidence_access_grants")):
        raise RuntimeError("Refusing to discard retained access history.")
    op.drop_table("evidence_access_events")
    op.drop_table("evidence_access_grants")
